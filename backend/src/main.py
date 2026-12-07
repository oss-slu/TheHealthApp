import base64
import os
import uuid
import bcrypt
from pathlib import Path
from contextlib import asynccontextmanager
from datetime import date, datetime, timedelta, timezone
from typing import Annotated, Optional
from pymongo.errors import DuplicateKeyError
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import (
    FastAPI, HTTPException, status, Depends, Request, UploadFile, File, Query,)
from fastapi.middleware.cors import CORSMiddleware
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from jose import jwt, JWTError
from pydantic import Field
from pydantic_settings import BaseSettings
from dotenv import load_dotenv
from slowapi import Limiter, _rate_limit_exceeded_handler
from slowapi.util import get_remote_address
from slowapi.errors import RateLimitExceeded
from beanie import init_beanie
from fastapi.responses import JSONResponse
from fastapi.exceptions import RequestValidationError
from fastapi.encoders import jsonable_encoder
from fastapi.staticfiles import StaticFiles

# --- 1. CONFIGURATION ---
load_dotenv(os.path.join(os.path.dirname(__file__), '..', '.env'))
_DEFAULT_ALLOWED_ORIGINS = (
    "http://localhost:5173,"
    "http://127.0.0.1:5173,"
    "http://localhost:5174,"
    "http://127.0.0.1:5174,"
    "http://localhost:3000,"
    "http://127.0.0.1:3000"
)


class Settings(BaseSettings):
    MONGO_URL: str
    MONGO_DB_NAME: str
    JWT_ACCESS_SECRET: str
    JWT_REFRESH_SECRET: str
    ACCESS_TOKEN_EXPIRE_MINUTES: int
    REFRESH_TOKEN_EXPIRE_DAYS: int
    ALLOWED_ORIGINS: str = Field(
        default=_DEFAULT_ALLOWED_ORIGINS,
        description="Comma-separated browser origins permitted for CORS (Vite :5173/5174, Dockerized UI :3000).",
    )
    ALLOWED_ORIGIN_REGEX: str | None = Field(default=None)
    INTEGRATIONS_ENABLED: bool = Field(
        default=False,
        description="Offer connected-health integrations. Core features never depend on them.",
    )

settings = Settings()

BASE_DIR = Path(__file__).resolve().parent.parent
UPLOAD_DIR = BASE_DIR / "uploads"
UPLOAD_DIR.mkdir(parents=True, exist_ok=True)

ALLOWED_PHOTO_TYPES = {
    "image/jpeg": ".jpg",
    "image/png": ".png",
    "image/webp": ".webp",
}
MAX_PHOTO_SIZE_BYTES = 5 * 1024 * 1024  # 5 MB

# --- 2. MODELS & SCHEMAS ---
from .models import (
    User,
    UserCreate,
    UserLogin,
    SignupResponse,
    TokenRefresh,
    TokenResponse,
    LogoutRequest,
    ForgotPasswordRequest,
    ForgotPasswordResponse,
    UserResponse,
    UserUpdate,
    ErrorDetail,
    ErrorResponse,
    SuccessResponse,
    RevokedToken,
    HealthRiskAssessment,
    HealthEvent,
    HealthEventCategory,
    HealthEventResponse,
    HealthTimelineResponse,
    HealthRiskInput,
    HealthRiskOutput,
    ConsentSubmit,
    ConsentStatusData,
    user_has_valid_consent,
    CURRENT_CONSENT_VERSION,
    age_from_date_of_birth,
    Questionnaire,
    QuestionnaireSubmit,
    Prescription,
    PrescriptionCreate,
    PrescriptionUpdate,
    PrescriptionResponse,
    DoseStatus,
    MedicationDose,
    MedicationDoseCreate,
    MedicationDoseResponse,
    ConnectionStatus,
    IntegrationConnection,
    IntegrationConnectionCreate,
    IntegrationConnectionResponse,
    ConnectionDisconnectRequest,
    ConnectionActionResult,
    IntegrationProviderInfo,
    IntegrationProvidersData,
    ImportedMeasurement,
    ImportedMeasurementResponse,
    MedicationReminder,
    MedicationReminderCreate,
    MedicationReminderUpdate,
    MedicationReminderResponse,
    DailyCheckIn,
    DailyCheckInCreate,
    DailyCheckInResponse,
    NextActionDismissal,
    HealthEventReference,
    HealthEventSource,
    NextActionDismissalCreate,
    GoalDocument,
    GoalCreate,
    GoalUpdate,
    GoalResponse,
)
from .integrations import PROVIDERS, get_provider, unsupported_types
from .risk_calculator import calculate_health_risk
from .health_summary import build_health_summary

limiter = Limiter(key_func=get_remote_address,default_limits=["100 per 15 minutes"])
security = HTTPBearer()
# --- 3. SECURITY & DEPENDENCIES ---

def create_access_token(user_id: str) -> str:
    expire = datetime.now(timezone.utc) + timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES)
    jti = str(uuid.uuid4())
    to_encode = {"exp": expire, "sub": user_id, "jti": jti}
    return jwt.encode(to_encode, settings.JWT_ACCESS_SECRET, algorithm="HS256")

def create_refresh_token(user_id: str) -> str:
    expire = datetime.now(timezone.utc) + timedelta(days=settings.REFRESH_TOKEN_EXPIRE_DAYS)
    jti = str(uuid.uuid4())
    to_encode = {"exp": expire, "sub": user_id, "jti": jti}
    return jwt.encode(to_encode, settings.JWT_REFRESH_SECRET, algorithm="HS256")

def verify_access_token(token: str) -> tuple[str, str]:
    try:
        payload = jwt.decode(token, settings.JWT_ACCESS_SECRET, algorithms=["HS256"])
        user_id = payload.get("sub")
        jti = payload.get("jti") or ""
        if user_id is None:
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Could not validate credentials")
        return user_id, jti
    except JWTError:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid or expired access token")

def verify_refresh_token(token: str) -> tuple[str, str]:
    try:
        payload = jwt.decode(token, settings.JWT_REFRESH_SECRET, algorithms=["HS256"])
        user_id = payload.get("sub")
        jti = payload.get("jti") or ""
        if user_id is None:
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid token")
        return user_id, jti
    except JWTError:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid token")

async def is_token_revoked(jti: str) -> bool:
    if not jti:
        return False
    doc = await RevokedToken.find_one(RevokedToken.jti == jti)
    return doc is not None

async def get_current_user(
    credentials: Annotated[HTTPAuthorizationCredentials, Depends(security)]
) -> User:
    token = credentials.credentials
    user_id, jti = verify_access_token(token)
    if await is_token_revoked(jti):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Token has been revoked")
    user = await User.get(uuid.UUID(user_id))
    if not user:
       raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="User not found")
    return user


async def require_health_consent(
    current_user: Annotated[User, Depends(get_current_user)],
) -> User:
    if not user_has_valid_consent(current_user):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Health features require completed consent for the current policy version",
        )
    return current_user


# --- 4. DATABASE LIFESPAN ---
def _mongo_connection_string() -> str:
    """Beanie 2.x uses PyMongo AsyncMongoClient; URI must include the database name."""
    url = settings.MONGO_URL.rstrip("/")
    if "?" in url:
        base, qs = url.split("?", 1)
        return f"{base}/{settings.MONGO_DB_NAME}?authSource=admin&{qs}"
    return f"{url}/{settings.MONGO_DB_NAME}?authSource=admin"


@asynccontextmanager
async def lifespan(app: FastAPI):
    await init_beanie(
        connection_string=_mongo_connection_string(),
        document_models=[
            User,
            RevokedToken,
            Questionnaire,
            HealthRiskAssessment,
            Prescription,
            MedicationDose,
            HealthEvent,
            IntegrationConnection,
            ImportedMeasurement,
            MedicationReminder,
            DailyCheckIn,
            NextActionDismissal,
            GoalDocument,
        ],
    )
    print("Database connection established.")
    yield

# --- 5. MAIN APP & ENDPOINTS ---
app = FastAPI(title="Simple Health App API (MongoDB)", lifespan=lifespan)
app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)
allowed_origins = [
    origin.strip() for origin in settings.ALLOWED_ORIGINS.split(",") if origin.strip()
]

app.add_middleware(
    CORSMiddleware,
    allow_origins=allowed_origins,
    allow_origin_regex=settings.ALLOWED_ORIGIN_REGEX,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.mount("/uploads", StaticFiles(directory=str(UPLOAD_DIR)), name="uploads")

@app.exception_handler(RequestValidationError)
async def validation_exception_handler(request: Request, exc: RequestValidationError):
    error = exc.errors()[0]
    message = f"Validation error in field '{error['loc'][-1]}': {error['msg']}"
    details = jsonable_encoder(exc.errors())
    
    error_detail = ErrorDetail(
        code="VALIDATION_ERROR",
        message=message,
        details=details
    )
    return JSONResponse(
        status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
        content={"success": False, "error": error_detail.model_dump()}
    )
@app.exception_handler(HTTPException)
async def http_exception_handler(request: Request, exc: HTTPException):
    if isinstance(exc.detail, dict):
        error_detail = ErrorDetail(
            code=exc.detail.get("code", "HTTP_ERROR"),
            message=exc.detail.get("message", str(exc.detail)),
            details=exc.detail.get("details"),
        )
    else:
        error_detail = ErrorDetail(
            code="HTTP_ERROR",
            message=str(exc.detail),
        )

    return JSONResponse(
        status_code=exc.status_code,
        content={
            "success": False,
            "error": error_detail.model_dump(),
        },
    )

@app.post("/api/v1/auth/signup", response_model=SuccessResponse[SignupResponse], tags=["Authentication"])
@limiter.limit("5 per minute")
async def signup_user(request: Request, payload: UserCreate):
    if await User.find_one(User.username == payload.username):
        raise HTTPException(status_code=409, detail="Username already exists")

    if await User.find_one(User.phone == payload.phone):
        raise HTTPException(
            status_code=409,
            detail={
                "code": "DUPLICATE_PHONE",
                "message": "Phone number is already in use",
            },
        )

    hashed_password = bcrypt.hashpw(
        payload.password.encode("utf-8"),
        bcrypt.gensalt(),
    ).decode("utf-8")

    new_user = User(
        **payload.model_dump(exclude={"password"}),
        password_hash=hashed_password,
    )

    try:
        await new_user.insert()
    except DuplicateKeyError as exc:
        key_pattern = (exc.details or {}).get("keyPattern", {})

        if "phone" in key_pattern:
            raise HTTPException(
                status_code=409,
                detail={
                    "code": "DUPLICATE_PHONE",
                    "message": "Phone number is already in use",
                },
            ) from exc

        if "username" in key_pattern:
            raise HTTPException(
                status_code=409,
                detail={
                    "code": "DUPLICATE_USERNAME",
                    "message": "Username is already in use",
                },
            ) from exc

        raise

    return SuccessResponse(
        data={
            "user": new_user,
            "tokens": {
                "access_token": create_access_token(str(new_user.id)),
                "refresh_token": create_refresh_token(str(new_user.id)),
            },
        }
    )



@app.patch("/api/v1/users/me", response_model=SuccessResponse[UserResponse], tags=["User"])
async def update_own_profile(payload: UserUpdate, current_user: Annotated[User, Depends(get_current_user)]):
    update_data = payload.model_dump(exclude_unset=True)
    if not update_data: return current_user
    if "phone" in update_data and update_data["phone"] != current_user.phone:
        if await User.find_one(User.phone == update_data["phone"]):
            raise HTTPException(
                status_code=409,
                detail={
                    "code": "DUPLICATE_PHONE",
                    "message": "Phone number is already in use",
                },
            )
    for key, value in update_data.items():
        setattr(current_user, key, value)
    if "date_of_birth" in update_data:
        current_user.age = None
    current_user.updated_at = datetime.utcnow()
    await current_user.save()
    return SuccessResponse(data=current_user)


@app.post("/api/v1/auth/login", response_model=SuccessResponse[SignupResponse], tags=["Authentication"])
@limiter.limit("5 per minute")
async def login_user(request: Request, payload: UserLogin):
    user = await User.find_one(User.username == payload.username)
    if not user or not bcrypt.checkpw(payload.password.encode('utf-8'), user.password_hash.encode('utf-8')):
        raise HTTPException(status_code=401, detail="Incorrect username or password")
    return SuccessResponse(data={
        "user": user,
        "tokens": {
            "access_token": create_access_token(str(user.id)),
            "refresh_token": create_refresh_token(str(user.id))
        }
    })


@app.post("/api/v1/auth/refresh", response_model=SuccessResponse[TokenResponse], tags=["Authentication"])
@limiter.limit("10/minute")
async def refresh_access_token(request: Request, payload: TokenRefresh):
    user_id, jti = verify_refresh_token(payload.refresh_token)
    if await is_token_revoked(jti):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Token has been revoked")
    return SuccessResponse(data={
        "access_token": create_access_token(user_id),
        "refresh_token": payload.refresh_token,
        "token_type": "bearer"
    })

@app.post("/api/v1/auth/logout", status_code=204, tags=["Authentication"])
async def logout_user(payload: LogoutRequest):
    from datetime import datetime as dt
    try:
        _, jti_refresh = verify_refresh_token(payload.refresh_token)
        if jti_refresh:
            exp = jwt.get_unverified_claims(payload.refresh_token).get("exp")
            exp_at = dt.fromtimestamp(exp, tz=timezone.utc) if exp else datetime.now(timezone.utc) + timedelta(days=7)
            await RevokedToken(jti=jti_refresh, exp_at=exp_at).insert()
    except (JWTError, HTTPException):
        pass
    if payload.access_token:
        try:
            _, jti_access = verify_access_token(payload.access_token)
            if jti_access:
                exp = jwt.get_unverified_claims(payload.access_token).get("exp")
                exp_at = dt.fromtimestamp(exp, tz=timezone.utc) if exp else datetime.now(timezone.utc) + timedelta(minutes=15)
                await RevokedToken(jti=jti_access, exp_at=exp_at).insert()
        except (JWTError, HTTPException):
            pass
    return None

@app.post("/api/v1/auth/forgot-password", response_model=SuccessResponse[ForgotPasswordResponse], tags=["Authentication"])
async def forgot_password(payload: ForgotPasswordRequest):
    print(f"Received forgot password request for: {payload.phoneOrEmail}")
    return SuccessResponse(data={
        "message": "If an account with this information exists, a reset link has been sent."
    })
@app.get("/api/v1/users/me", response_model=SuccessResponse[UserResponse], tags=["User"])
async def get_own_profile(current_user: Annotated[User, Depends(get_current_user)]):
    return SuccessResponse(data=current_user)


def _export_profile_photo(photo_url: str | None) -> dict | None:
    """Embed the stored profile photo so the export does not depend on the server staying reachable."""
    if not photo_url:
        return None
    photo = {"url": photo_url, "content_type": None, "data_base64": None}
    if not photo_url.startswith("/uploads/"):
        return photo
    path = (BASE_DIR / photo_url.lstrip("/")).resolve()
    if path.parent != UPLOAD_DIR.resolve() or not path.is_file():
        return photo
    content_types = {extension: content_type for content_type, extension in ALLOWED_PHOTO_TYPES.items()}
    photo["content_type"] = content_types.get(path.suffix.lower())
    photo["data_base64"] = base64.b64encode(path.read_bytes()).decode("ascii")
    return photo


@app.get("/api/v1/users/me/data-export", tags=["User"], summary="Export the current user's stored data")
async def export_own_data(current_user: Annotated[User, Depends(get_current_user)]):
    questionnaires = await Questionnaire.find({"user_id": current_user.id}).sort("created_at").to_list()
    risk_assessments = await HealthRiskAssessment.find({"user_id": current_user.id}).sort("created_at").to_list()
    connections = await IntegrationConnection.find({"user_id": current_user.id}).sort("connected_at").to_list()
    imported = await ImportedMeasurement.find({"user_id": current_user.id}).sort("recorded_at").to_list()

    export = {
        "schema_version": "1.2",
        "exported_at": datetime.now(timezone.utc),
        "profile": {
            "username": current_user.username,
            "name": current_user.name,
            "date_of_birth": current_user.date_of_birth,
            "age": current_user.age,
            "gender": current_user.gender,
            "phone": current_user.phone,
            "photo_url": current_user.photo_url,
            "photo": _export_profile_photo(current_user.photo_url),
            "created_at": current_user.created_at,
            "updated_at": current_user.updated_at,
        },
        "consent": {
            "consent_given": current_user.consent_given,
            "data_usage": current_user.data_usage,
            "marketing": current_user.marketing,
            "version": current_user.consent_version,
            "recorded_at": current_user.consent_timestamp,
            "current_policy_version": CURRENT_CONSENT_VERSION,
            "valid_for_current_policy": user_has_valid_consent(current_user),
        },
        "questionnaires": [
            {
                "id": str(record.id),
                "submitted_at": record.created_at,
                "updated_at": record.updated_at,
                "first_name": record.first_name,
                "last_name": record.last_name,
                "date_of_birth": record.date_of_birth,
                "gender": record.gender,
                "email": record.email,
                "phone": record.phone,
                "existing_conditions": record.existing_conditions,
                "allergies": record.allergies,
                "current_medications": record.current_medications,
                "family_history": record.family_history,
                "exercise_frequency": record.exercise_frequency,
                "diet_type": record.diet_type,
                "smoking_status": record.smoking_status,
                "alcohol_consumption": record.alcohol_consumption,
                "sleep_hours": record.sleep_hours,
                "stress_level": record.stress_level,
            }
            for record in questionnaires
        ],
        "risk_assessments": [
            {
                "id": str(record.id),
                "assessed_at": record.created_at,
                "result": record.result.model_dump(mode="json"),
            }
            for record in risk_assessments
        ],
        "integrations": {
            "connections": [
                {
                    "id": str(connection.id),
                    "provider": connection.provider,
                    "granted_types": connection.granted_types,
                    "status": connection.status,
                    "connected_at": connection.connected_at,
                    "disconnected_at": connection.disconnected_at,
                    "updated_at": connection.updated_at,
                }
                for connection in connections
            ],
            "imported_measurements": [
                {
                    "id": str(record.id),
                    "connection_id": str(record.connection_id),
                    "provider": record.provider,
                    "source_record_id": record.source_record_id,
                    "measurement_type": record.measurement_type,
                    "value": record.value,
                    "unit": record.unit,
                    "recorded_at": record.recorded_at,
                    "imported_at": record.imported_at,
                }
                for record in imported
            ],
        },
    }
    return JSONResponse(
        content=jsonable_encoder(export),
        headers={
            "Cache-Control": "no-store",
        },
    )


@app.post("/api/v1/consent", response_model=SuccessResponse[UserResponse], tags=["Consent"])
@limiter.limit("10/minute")
async def submit_consent(
    request: Request,
    payload: ConsentSubmit,
    current_user: Annotated[User, Depends(get_current_user)],
):
    current_user.consent_given = True
    current_user.data_usage = payload.data_usage
    current_user.marketing = payload.marketing
    current_user.consent_version = payload.version
    current_user.consent_timestamp = datetime.now(timezone.utc)
    current_user.updated_at = datetime.utcnow()
    await current_user.save()
    return SuccessResponse(data=current_user)

@app.post(
        "/api/v1/questionnaire/submit",
        response_model=SuccessResponse[dict],
        tags=["Questionnaire"],
        summary="Submit health questionnaire",
)
async def submit_questionnaire(
    payload: QuestionnaireSubmit,
    current_user: Annotated[User, Depends(require_health_consent)],
):
    if current_user.date_of_birth != payload.dateOfBirth:
        current_user.date_of_birth = payload.dateOfBirth
        current_user.age = None
        await current_user.save()

    questionnaire = Questionnaire(
        user_id=current_user.id,
        first_name=payload.firstName,
        last_name=payload.lastName,
        date_of_birth=current_user.date_of_birth.isoformat(),
        gender=payload.gender,
        email=payload.email,
        phone=payload.phone,
        existing_conditions=payload.existingConditions,
        allergies=payload.allergies,
        current_medications=payload.currentMedications,
        family_history=payload.familyHistory,
        exercise_frequency=payload.exerciseFrequency,
        diet_type=payload.dietType,
        smoking_status=payload.smokingStatus,
        alcohol_consumption=payload.alcoholConsumption,
        sleep_hours=payload.sleepHours,
        stress_level=payload.stressLevel,
    )

    await questionnaire.insert()

    now = datetime.now(timezone.utc)

    try:
        event = HealthEvent(
            user_id=current_user.id,
            category=HealthEventCategory.assessment,
            source=HealthEventSource.questionnaire,
            occurred_at=now,
            created_at=now,
            detail_reference=HealthEventReference(
                entity_type="questionnaire",
                entity_id=questionnaire.timeline_reference_id,
            ),
        )
        await event.insert()
    except Exception:
        # Roll back the questionnaire if its timeline event cannot be saved.
        try:
            await questionnaire.delete()
        except Exception:
            pass

        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="An error occurred while recording the questionnaire in the timeline",
        )

    return SuccessResponse(
        data={
            "message": "Questionnaire submitted successfully",
            "questionnaire_id": str(questionnaire.id),
        }
    )

@app.get(
    "/api/v1/questionnaire/status",
    response_model=SuccessResponse[dict],
)
async def get_questionnaire_status(
    current_user: Annotated[User, Depends(require_health_consent)],
):
    questionnaire = await Questionnaire.find_one({"user_id": current_user.id})

    return SuccessResponse(
        data={
            "completed": questionnaire is not None,
        }
    )


@app.get(
    "/api/v1/users/me/next-action",
    response_model=SuccessResponse[dict],
    tags=["Dashboard"],
    summary="Get the authenticated user's next dashboard action",
)
async def get_next_action(
    current_user: Annotated[User, Depends(require_health_consent)],
):
    questionnaire = await Questionnaire.find_one({"user_id": current_user.id})

    if questionnaire is not None:
        return SuccessResponse(data={"action": None})

    dismissal = await NextActionDismissal.find_one(
        {
            "user_id": current_user.id,
            "action_key": "complete_questionnaire",
        }
    )

    if dismissal is not None:
        return SuccessResponse(data={"action": None})

    return SuccessResponse(
        data={
            "action": {
                "key": "complete_questionnaire",
                "href": "/questionnaire",
            }
        }
    )


@app.post(
    "/api/v1/users/me/next-action/dismiss",
    response_model=SuccessResponse[dict],
    tags=["Dashboard"],
    summary="Dismiss the authenticated user's next dashboard action",
)
async def dismiss_next_action(
    payload: NextActionDismissalCreate,
    current_user: Annotated[User, Depends(require_health_consent)],
):
    questionnaire = await Questionnaire.find_one({"user_id": current_user.id})

    if questionnaire is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="This action is no longer available",
        )

    dismissal = await NextActionDismissal.find_one(
        {
            "user_id": current_user.id,
            "action_key": payload.action_key,
        }
    )

    if dismissal is None:
        dismissal = NextActionDismissal(
            user_id=current_user.id,
            action_key=payload.action_key,
        )

        try:
            await dismissal.insert()
        except DuplicateKeyError:
            # Another request may have dismissed the action first.
            pass

    return SuccessResponse(data={"dismissed": True})


@app.get(
    "/api/v1/users/me/health-summary",
    response_model=SuccessResponse[dict],
    tags=["Health Summary"],
    summary="Generate a personal health summary",
)
async def get_health_summary(
    current_user: Annotated[User, Depends(require_health_consent)],
    start_date: date | None = None,
    end_date: date | None = None,
    start_at: datetime | None = None,
    end_before: datetime | None = None,
):
    if start_date and end_date and start_date > end_date:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Start date must be on or before end date",
        )
    if (start_at is None) != (end_before is None) or (
        start_at is not None and end_before is not None and start_at >= end_before
    ):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Start and end date boundaries must define a valid period",
        )

    range_start = (
        _mongo_utc_naive(start_at)
        if start_at
        else datetime.combine(start_date, datetime.min.time()) if start_date else None
    )
    range_end = (
        _mongo_utc_naive(end_before)
        if end_before
        else datetime.combine(end_date + timedelta(days=1), datetime.min.time()) if end_date else None
    )

    questionnaire_filter = {"user_id": current_user.id}
    questionnaire_dates = {}
    if range_start:
        questionnaire_dates["$gte"] = range_start
    if range_end:
        questionnaire_dates["$lt"] = range_end
    if questionnaire_dates:
        questionnaire_filter["created_at"] = questionnaire_dates

    questionnaires = await Questionnaire.find(questionnaire_filter).sort("-created_at").to_list()
    risk_filter = {"user_id": current_user.id}
    risk_dates = {}
    if range_start:
        risk_dates["$gte"] = range_start
    if range_end:
        risk_dates["$lt"] = range_end
    if risk_dates:
        risk_filter["created_at"] = risk_dates
    risk_assessments = await HealthRiskAssessment.find(risk_filter).sort("-created_at").to_list()
    return SuccessResponse(
        data=build_health_summary(current_user, questionnaires, risk_assessments, start_date, end_date)
    )


def _mongo_utc_naive(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value
    return value.astimezone(timezone.utc).replace(tzinfo=None)


def _get_local_check_in_date(timezone_name: str) -> date:
    """Return today's date in a validated IANA timezone."""
    try:
        return datetime.now(ZoneInfo(timezone_name)).date()
    except (ZoneInfoNotFoundError, ValueError):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="A valid IANA timezone is required",
        )


@app.get(
    "/api/v1/users/me/daily-check-in",
    response_model=SuccessResponse[dict],
    tags=["Daily Check-In"],
    summary="Get the authenticated user's daily check-in",
)
async def get_daily_check_in(
    current_user: Annotated[User, Depends(require_health_consent)],
    timezone_name: str = Query(
        ...,
        alias="timezone",
        min_length=1,
        max_length=100,
    ),
):
    check_in_date = _get_local_check_in_date(timezone_name)

    try:
        check_in = await DailyCheckIn.find_one(
            {
                "user_id": current_user.id,
                "check_in_date": check_in_date,
            }
        )

        return SuccessResponse(
            data={
                "completed": check_in is not None,
                "check_in": (
                    DailyCheckInResponse.model_validate(check_in)
                    if check_in
                    else None
                ),
            }
        )
    except Exception:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="An error occurred while retrieving the daily check-in",
        )


@app.post(
    "/api/v1/users/me/daily-check-in",
    response_model=SuccessResponse[DailyCheckInResponse],
    tags=["Daily Check-In"],
    summary="Submit the authenticated user's daily check-in",
)
async def submit_daily_check_in(
    payload: DailyCheckInCreate,
    current_user: Annotated[User, Depends(require_health_consent)],
    timezone_name: str = Query(
        ...,
        alias="timezone",
        min_length=1,
        max_length=100,
    ),
):
    check_in_date = _get_local_check_in_date(timezone_name)
    now = datetime.now(timezone.utc)

    check_in = DailyCheckIn(
        user_id=current_user.id,
        check_in_date=check_in_date,
        feeling=payload.feeling,
        created_at=now,
    )

    try:
        await check_in.insert()
    except DuplicateKeyError:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="You have already completed today's check-in",
        )
    except Exception:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="An error occurred while saving the daily check-in",
        )

    try:
        event = HealthEvent(
            user_id=current_user.id,
            category=HealthEventCategory.check_in,
            source=HealthEventSource.daily_check_in,
            occurred_at=now,
            created_at=now,
            detail_reference=HealthEventReference(
                entity_type="daily_check_in",
                entity_id=check_in.id,
            ),
        )
        await event.insert()
    except Exception:
        # Roll back the check-in if its timeline event cannot be saved.
        try:
            await check_in.delete()
        except Exception:
            pass

        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="An error occurred while recording the check-in in the timeline",
        )

    return SuccessResponse(
        data=DailyCheckInResponse.model_validate(check_in)
    )


@app.get(
    "/api/v1/users/me/health-timeline",
    response_model=SuccessResponse[HealthTimelineResponse],
    tags=["Health Timeline"],
    summary="Get the authenticated user's health timeline",
)
async def get_health_timeline(
    current_user: Annotated[User, Depends(require_health_consent)],
    limit: int = Query(20, ge=1, le=100),
    offset: int = Query(0, ge=0),
    category: HealthEventCategory | None = None,
    start_at: datetime | None = None,
    end_before: datetime | None = None,
):
    if (start_at is None) != (end_before is None):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Both start_at and end_before must be provided together",
        )

    if start_at is not None and end_before is not None:
        if (
            start_at.tzinfo is None
            or start_at.utcoffset() is None
            or end_before.tzinfo is None
            or end_before.utcoffset() is None
            or start_at >= end_before
        ):
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="Date boundaries must be timezone-aware and start_at must precede end_before",
            )

    event_filter = {"user_id": current_user.id}

    if category is not None:
        event_filter["category"] = category

    if start_at is not None and end_before is not None:
        event_filter["occurred_at"] = {
            "$gte": _mongo_utc_naive(start_at),
            "$lt": _mongo_utc_naive(end_before),
        }

    try:
        query = HealthEvent.find(event_filter)
        total = await query.count()

        events = await (
            query.sort("-occurred_at", "-_id")
            .skip(offset)
            .limit(limit)
            .to_list()
        )

        return SuccessResponse(
            data=HealthTimelineResponse(
                events=[
                    HealthEventResponse.model_validate(event)
                    for event in events
                    ],
                    total=total,
                    limit=limit,
                    offset=offset,
                    has_more=offset + len(events) < total,
                )
            )
    except Exception:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="An error occurred while retrieving the health timeline",
        )


@app.get("/api/v1/consent/status", response_model=SuccessResponse[ConsentStatusData], tags=["Consent"])
async def consent_status(current_user: Annotated[User, Depends(get_current_user)]):
    return SuccessResponse(
        data=ConsentStatusData(
            consent_given=user_has_valid_consent(current_user),
            version=current_user.consent_version or "",
        )
    )


@app.post("/api/v1/users/me/photo", response_model=SuccessResponse[UserResponse], tags=["User"])
async def upload_profile_photo(
    file: UploadFile = File(...),
    current_user: Annotated[User, Depends(get_current_user)] = None,
):
    if file.content_type not in ALLOWED_PHOTO_TYPES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Unsupported file type. Please upload a JPG, PNG, or WEBP image.",
        )

    contents = await file.read()
    if not contents:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Uploaded file is empty.",
        )

    if len(contents) > MAX_PHOTO_SIZE_BYTES:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail="Image is too large. Maximum allowed size is 5MB.",
        )

    extension = ALLOWED_PHOTO_TYPES[file.content_type]
    filename = f"{uuid.uuid4()}{extension}"
    filepath = UPLOAD_DIR / filename

    with open(filepath, "wb") as buffer:
        buffer.write(contents)

    if current_user.photo_url and current_user.photo_url.startswith("/uploads/"):
        old_path = BASE_DIR / current_user.photo_url.lstrip("/")
        if old_path.exists():
            try:
                old_path.unlink()
            except OSError:
                pass

    current_user.photo_url = f"/uploads/{filename}"
    current_user.updated_at = datetime.utcnow()
    await current_user.save()

    return SuccessResponse(data=current_user)

@app.post(
    "/api/v1/health/risk-assessment",
    response_model=SuccessResponse[HealthRiskOutput],
    tags=["Health Assessment"],
    summary="Calculate cardiovascular health risk",
    description="""
    Calculate 10-year cardiovascular disease risk using a simplified Framingham Risk Score model.
    
    This endpoint processes questionnaire inputs and generates a health risk assessment including:
    - Risk score (0-100 percentage)
    - Risk category (low, moderate, high, very_high)
    - Factor breakdown showing contribution of each risk factor
    - Personalized recommendations based on inputs
    
    **Input Requirements:**
    - Age: 20-120 years
    - Gender: male or female (required for risk calculation)
    - Total Cholesterol: 100-500 mg/dL
    - HDL Cholesterol: 10-150 mg/dL (must be less than total cholesterol)
    - Systolic Blood Pressure: 70-250 mmHg
    - Blood Pressure Treatment: yes/no
    - Smoking Status: current/former/never
    - Diabetes Status: yes/no/prediabetes
    """
)
@limiter.limit("30 per minute")
async def calculate_risk_assessment(
    request: Request,
    payload: HealthRiskInput,
    current_user: Annotated[User, Depends(require_health_consent)],
):
    """
    Process health questionnaire data and return cardiovascular risk assessment.
    
    Requires authentication. Rate limited to 30 requests per minute.
    """
    if current_user.date_of_birth is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Add your date of birth to your profile before calculating risk",
        )
    age = age_from_date_of_birth(current_user.date_of_birth)
    if age < 20:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Risk assessment requires an age of at least 20",
        )
    try:
        result = calculate_health_risk(payload.model_copy(update={"age": age}))
        assessment = HealthRiskAssessment(
            user_id=current_user.id,
            result=HealthRiskOutput.model_validate(result),
        )
        await assessment.insert()
        return SuccessResponse(data=result)
    except ValueError as e:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(e)
        )
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="An error occurred while calculating risk assessment"
        )


@app.post(
    "/api/v1/health/risk-assessment/anonymous",
    response_model=SuccessResponse[HealthRiskOutput],
    tags=["Health Assessment"],
    summary="Calculate cardiovascular health risk (no auth required)",
    description="""
    Same as /api/v1/health/risk-assessment but does not require authentication.
    Useful for public health awareness tools and quick assessments.
    
    Rate limited more strictly to prevent abuse.
    """
)
@limiter.limit("10 per minute")
async def calculate_risk_assessment_anonymous(
    request: Request,
    payload: HealthRiskInput
):
    """
    Process health questionnaire data and return cardiovascular risk assessment.
    
    No authentication required. Rate limited to 10 requests per minute.
    """
    if payload.date_of_birth is None:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Date of birth is required to calculate risk",
        )
    age = age_from_date_of_birth(payload.date_of_birth)
    if age < 20:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Risk assessment requires an age of at least 20",
        )
    try:
        result = calculate_health_risk(payload.model_copy(update={"age": age}))
        return SuccessResponse(data=result)
    except ValueError as e:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(e)
        )
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="An error occurred while calculating risk assessment"
        )


@app.get("/healthz", tags=["System"])
def health_check():
    return {"success": True, "data": {"status": "ok"}}

@app.post(
    "/api/v1/prescriptions",
    response_model=SuccessResponse[PrescriptionResponse],
)
async def create_prescription(
    prescription_data: PrescriptionCreate,
    current_user: Annotated[User, Depends(require_health_consent)],
):
    prescription = Prescription(
        user_id=current_user.id,
        medication_name=prescription_data.medication_name,
        dosage=prescription_data.dosage,
        frequency=prescription_data.frequency,
        next_dose=prescription_data.next_dose,
    )

    await prescription.insert()

    return SuccessResponse(
        data=PrescriptionResponse.model_validate(prescription)
    )

@app.get(
    "/api/v1/prescriptions",
    response_model=SuccessResponse[list[PrescriptionResponse]],
)
async def get_prescriptions(
    current_user: Annotated[User, Depends(require_health_consent)],
):
    prescriptions = await Prescription.find(
        Prescription.user_id == current_user.id,
        Prescription.archived == False,
    ).to_list()

    return SuccessResponse(
        data=[
            PrescriptionResponse.model_validate(prescription)
            for prescription in prescriptions
        ]
    )

@app.put(
    "/api/v1/prescriptions/{prescription_id}",
    response_model=SuccessResponse[PrescriptionResponse],
)
async def update_prescription(
    prescription_id: uuid.UUID,
    prescription_data: PrescriptionUpdate,
    current_user: Annotated[User, Depends(require_health_consent)],
):
    prescription = await Prescription.find_one(
    Prescription.id == prescription_id,
    Prescription.user_id == current_user.id,
    Prescription.archived == False,
)

    if not prescription:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Prescription not found",
        )

    update_data = prescription_data.model_dump(exclude_unset=True)

    for field, value in update_data.items():
        setattr(prescription, field, value)

    prescription.updated_at = datetime.utcnow()

    await prescription.save()

    return SuccessResponse(
        data=PrescriptionResponse.model_validate(prescription)
    )

@app.patch(
    "/api/v1/prescriptions/{prescription_id}/archive",
    response_model=SuccessResponse[PrescriptionResponse],
)
async def archive_prescription(
    prescription_id: uuid.UUID,
    current_user: Annotated[User, Depends(require_health_consent)],
):
    prescription = await Prescription.find_one(
    Prescription.id == prescription_id,
    Prescription.user_id == current_user.id,
    Prescription.archived == False,
)

    if not prescription:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Prescription not found",
        )

    prescription.archived = True
    prescription.archived_at = datetime.utcnow()
    prescription.updated_at = datetime.utcnow()

    await prescription.save()

    return SuccessResponse(
        data=PrescriptionResponse.model_validate(prescription)
    )



@app.post(
    "/api/v1/prescriptions/{prescription_id}/doses",
    response_model=SuccessResponse[MedicationDoseResponse],
)
async def record_medication_dose(
    prescription_id: uuid.UUID,
    dose_data: MedicationDoseCreate,
    current_user: Annotated[User, Depends(require_health_consent)],
):
    prescription = await Prescription.find_one(
        Prescription.id == prescription_id,
        Prescription.user_id == current_user.id,
        Prescription.archived == False,
    )

    if not prescription:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Prescription not found",
        )

    existing_dose = await MedicationDose.find_one(
        MedicationDose.user_id == current_user.id,
        MedicationDose.prescription_id == prescription.id,
        MedicationDose.scheduled_date == dose_data.scheduled_date,
    )

    if existing_dose:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A dose record already exists for this scheduled date",
        )
    dose = MedicationDose(
        user_id=current_user.id,
        prescription_id=prescription.id,
        scheduled_date=dose_data.scheduled_date,
        status=dose_data.status,
    )

    try:
        await dose.insert()
    except DuplicateKeyError:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A dose record already exists for this scheduled date",
        )

    return SuccessResponse(
        data=MedicationDoseResponse.model_validate(dose)
    )


@app.get(
    "/api/v1/prescriptions/{prescription_id}/doses",
    response_model=SuccessResponse[list[MedicationDoseResponse]],
)
async def get_medication_doses(
    prescription_id: uuid.UUID,
    current_user: Annotated[User, Depends(require_health_consent)],
):
    prescription = await Prescription.find_one(
        Prescription.id == prescription_id,
        Prescription.user_id == current_user.id,
        Prescription.archived == False,
    )

    if not prescription:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Prescription not found",
        )

    doses = await MedicationDose.find(
        MedicationDose.user_id == current_user.id,
        MedicationDose.prescription_id == prescription.id,
    ).sort(-MedicationDose.recorded_at).to_list()

    return SuccessResponse(
        data=[
            MedicationDoseResponse.model_validate(dose)
            for dose in doses
        ]
    )


def _own_imported_measurements(connection: IntegrationConnection):
    # Filter by user as well as connection so a query can never reach another user's records.
    return ImportedMeasurement.find(
        ImportedMeasurement.user_id == connection.user_id,
        ImportedMeasurement.connection_id == connection.id,
    )


async def _connection_response(connection: IntegrationConnection) -> IntegrationConnectionResponse:
    response = IntegrationConnectionResponse.model_validate(connection)
    response.imported_count = await _own_imported_measurements(connection).count()
    return response


async def _get_own_connection(connection_id: uuid.UUID, user: User) -> IntegrationConnection:
    connection = await IntegrationConnection.find_one(
        IntegrationConnection.id == connection_id,
        IntegrationConnection.user_id == user.id,
    )
    if not connection:
        # Same response for missing and other users' connections, so IDs cannot be probed.
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={"code": "CONNECTION_NOT_FOUND", "message": "Connection not found"},
        )
    return connection


@app.get(
    "/api/v1/integrations/providers",
    response_model=SuccessResponse[IntegrationProvidersData],
    tags=["Integrations"],
)
async def list_integration_providers(
    current_user: Annotated[User, Depends(get_current_user)],
):
    providers = []
    if settings.INTEGRATIONS_ENABLED:
        providers = [
            IntegrationProviderInfo(
                id=provider.id,
                name=provider.name,
                supported_types=list(provider.supported_types),
                limitations=provider.limitations,
            )
            for provider in PROVIDERS.values()
        ]
    return SuccessResponse(
        data=IntegrationProvidersData(
            enabled=settings.INTEGRATIONS_ENABLED,
            providers=providers,
        )
    )


@app.get(
    "/api/v1/users/me/connections",
    response_model=SuccessResponse[list[IntegrationConnectionResponse]],
    tags=["Integrations"],
)
async def list_own_connections(
    current_user: Annotated[User, Depends(get_current_user)],
):
    # Not gated by consent or the feature flag: users must always be able to see what is connected.
    connections = await IntegrationConnection.find(
        IntegrationConnection.user_id == current_user.id,
    ).sort(+IntegrationConnection.connected_at).to_list()

    return SuccessResponse(
        data=[await _connection_response(connection) for connection in connections]
    )


@app.get(
    "/api/v1/users/me/measurements",
    response_model=SuccessResponse[list[ImportedMeasurementResponse]],
    tags=["Integrations"],
)
async def list_own_imported_measurements(
    current_user: Annotated[User, Depends(require_health_consent)],
    limit: int = Query(20, ge=1, le=100),
):
    measurements = await (
        ImportedMeasurement.find(ImportedMeasurement.user_id == current_user.id)
        .sort(-ImportedMeasurement.recorded_at)
        .limit(limit)
        .to_list()
    )

    return SuccessResponse(
        data=[
            ImportedMeasurementResponse.model_validate(measurement)
            for measurement in measurements
        ]
    )


@app.post(
    "/api/v1/users/me/connections",
    response_model=SuccessResponse[IntegrationConnectionResponse],
    tags=["Integrations"],
)
async def grant_connection(
    connection_data: IntegrationConnectionCreate,
    current_user: Annotated[User, Depends(require_health_consent)],
):
    if not settings.INTEGRATIONS_ENABLED:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail={
                "code": "INTEGRATIONS_DISABLED",
                "message": "Connected-health integrations are not enabled",
            },
        )

    provider = get_provider(connection_data.provider)
    if not provider:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={
                "code": "UNKNOWN_PROVIDER",
                "message": f"Unknown provider '{connection_data.provider}'",
            },
        )

    unsupported = unsupported_types(provider, connection_data.granted_types)
    if unsupported:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={
                "code": "UNSUPPORTED_MEASUREMENT_TYPE",
                "message": f"{provider.name} does not support the requested measurement types",
                "details": [measurement_type.value for measurement_type in unsupported],
            },
        )

    now = datetime.now(timezone.utc)
    connection = await IntegrationConnection.find_one(
        IntegrationConnection.user_id == current_user.id,
        IntegrationConnection.provider == provider.id,
    )

    # A new grant replaces the previous one, so permissions always match the user's latest choice.
    if connection:
        connection.granted_types = connection_data.granted_types
        connection.status = ConnectionStatus.connected
        connection.connected_at = now
        connection.disconnected_at = None
        connection.updated_at = now
        await connection.save()
    else:
        connection = IntegrationConnection(
            user_id=current_user.id,
            provider=provider.id,
            granted_types=connection_data.granted_types,
            connected_at=now,
            updated_at=now,
        )
        try:
            await connection.insert()
        except DuplicateKeyError:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="This provider is already being connected",
            )

    return SuccessResponse(data=await _connection_response(connection))


# Disconnecting and deleting imported data are never gated by consent or the feature flag:
# users must always be able to withdraw access and remove what was imported.
@app.post(
    "/api/v1/users/me/connections/{connection_id}/disconnect",
    response_model=SuccessResponse[ConnectionActionResult],
    tags=["Integrations"],
)
async def disconnect_connection(
    connection_id: uuid.UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    payload: ConnectionDisconnectRequest | None = None,
):
    payload = payload or ConnectionDisconnectRequest()
    connection = await _get_own_connection(connection_id, current_user)

    # Disconnecting twice is not an error; the original disconnect time is kept.
    if connection.status != ConnectionStatus.disconnected:
        now = datetime.now(timezone.utc)
        connection.status = ConnectionStatus.disconnected
        connection.disconnected_at = now
        connection.updated_at = now
        await connection.save()

    deleted_count = 0
    if payload.delete_imported_data:
        result = await _own_imported_measurements(connection).delete()
        deleted_count = result.deleted_count if result else 0

    return SuccessResponse(
        data=ConnectionActionResult(
            connection=await _connection_response(connection),
            deleted_count=deleted_count,
        )
    )


@app.delete(
    "/api/v1/users/me/connections/{connection_id}/measurements",
    response_model=SuccessResponse[ConnectionActionResult],
    tags=["Integrations"],
)
async def delete_imported_measurements(
    connection_id: uuid.UUID,
    current_user: Annotated[User, Depends(get_current_user)],
):
    connection = await _get_own_connection(connection_id, current_user)
    result = await _own_imported_measurements(connection).delete()

    return SuccessResponse(
        data=ConnectionActionResult(
            connection=await _connection_response(connection),
            deleted_count=result.deleted_count if result else 0,
        )
    )


@app.post(
    "/api/v1/prescriptions/{prescription_id}/reminder",
    response_model=SuccessResponse[MedicationReminderResponse],
    status_code=status.HTTP_201_CREATED,
)
async def create_medication_reminder(
    prescription_id: uuid.UUID,
    reminder_data: MedicationReminderCreate,
    current_user: Annotated[User, Depends(require_health_consent)],
):
    prescription = await Prescription.find_one(
        Prescription.id == prescription_id,
        Prescription.user_id == current_user.id,
        Prescription.archived == False,
    )

    if not prescription:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Prescription not found",
        )

    existing_reminder = await MedicationReminder.find_one(
        MedicationReminder.user_id == current_user.id,
        MedicationReminder.prescription_id == prescription.id,
    )

    if existing_reminder:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A reminder already exists for this prescription",
        )

    now = datetime.now(timezone.utc)
    reminder = MedicationReminder(
        user_id=current_user.id,
        prescription_id=prescription.id,
        reminder_time=reminder_data.reminder_time,
        enabled=False,
        paused=False,
        created_at=now,
        updated_at=now,
    )
    try:
        await reminder.insert()
    except DuplicateKeyError:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A reminder already exists for this prescription",
        )

    return SuccessResponse(
        data=MedicationReminderResponse.model_validate(reminder)
    )


@app.get(
    "/api/v1/prescriptions/{prescription_id}/reminder",
    response_model=SuccessResponse[
        Optional[MedicationReminderResponse]
    ],
)
async def get_medication_reminder(
    prescription_id: uuid.UUID,
    current_user: Annotated[User, Depends(require_health_consent)],
):
    prescription = await Prescription.find_one(
        Prescription.id == prescription_id,
        Prescription.user_id == current_user.id,
        Prescription.archived == False,
    )

    if not prescription:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Prescription not found",
        )

    reminder = await MedicationReminder.find_one(
        MedicationReminder.user_id == current_user.id,
        MedicationReminder.prescription_id == prescription.id,
    )

    if not reminder:
        return SuccessResponse(data=None)

    return SuccessResponse(
        data=MedicationReminderResponse.model_validate(reminder)
    )


@app.patch(
    "/api/v1/prescriptions/{prescription_id}/reminder",
    response_model=SuccessResponse[MedicationReminderResponse],
)
async def update_medication_reminder(
    prescription_id: uuid.UUID,
    reminder_data: MedicationReminderUpdate,
    current_user: Annotated[User, Depends(require_health_consent)],
):
    prescription = await Prescription.find_one(
        Prescription.id == prescription_id,
        Prescription.user_id == current_user.id,
        Prescription.archived == False,
    )

    if not prescription:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Prescription not found",
        )

    reminder = await MedicationReminder.find_one(
        MedicationReminder.user_id == current_user.id,
        MedicationReminder.prescription_id == prescription.id,
    )

    if not reminder:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Reminder not found",
        )

    updates = reminder_data.model_dump(exclude_unset=True)

    if not updates:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="At least one reminder setting must be provided",
        )

    if (
        updates.get("paused", reminder.paused)
        and not updates.get("enabled", reminder.enabled)
    ):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="A disabled reminder cannot be paused",
        )

    for field, value in updates.items():
        setattr(reminder, field, value)

    reminder.updated_at = datetime.now(timezone.utc)
    await reminder.save()

    return SuccessResponse(
        data=MedicationReminderResponse.model_validate(reminder)
    )
