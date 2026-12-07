import uuid
import re
from beanie import Document, Indexed
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator, model_validator
from enum import Enum
from datetime import date, datetime, timezone
from typing import Optional, Annotated, Generic, TypeVar, Any, Literal
from pymongo import IndexModel

# --- Consent (must match frontend CURRENT_CONSENT_VERSION) ---
CURRENT_CONSENT_VERSION = "v1.0"

# --- Shared Enum ---
class GenderEnum(str, Enum):
    female = "female"; male = "male"; other = "other"; na = "na"


def age_from_date_of_birth(date_of_birth: date, today: date | None = None) -> int:
    current_date = today or datetime.now(timezone.utc).date()
    if date_of_birth > current_date:
        raise ValueError("Date of birth cannot be in the future")

    return current_date.year - date_of_birth.year - (
        (current_date.month, current_date.day)
        < (date_of_birth.month, date_of_birth.day)
    )


def validate_date_of_birth(date_of_birth: date) -> date:
    age = age_from_date_of_birth(date_of_birth)
    if age < 13 or age > 120:
        raise ValueError("Date of birth must correspond to an age between 13 and 120")
    return date_of_birth


def normalize_phone(phone: Any) -> Any:
    """Normalize phone number by removing formatting characters while preserving a leading '+'.

    Leaves non-string values unchanged so Pydantic can report validation errors.
    """
    if not isinstance(phone, str):
        return phone
    stripped = phone.strip()
    if not stripped:
        return stripped
    has_plus = stripped.startswith("+")
    rest = stripped[1:] if has_plus else stripped
    cleaned = re.sub(r'[\s\-().+]', '', rest)
    return f"+{cleaned}" if has_plus else cleaned


# --- Database Model ---
class User(Document):
    id: uuid.UUID = Field(default_factory=uuid.uuid4)
    username: Annotated[str, Indexed(unique=True)]
    name: str = Field(min_length=2, max_length=50)
    date_of_birth: Optional[date] = None
    age: Optional[int] = None
    gender: GenderEnum
    phone: Annotated[str, Indexed(unique=True)]
    password_hash: str
    photo_url: Optional[str] = None
    consent_given: bool = False
    consent_timestamp: Optional[datetime] = None
    consent_version: Optional[str] = None
    data_usage: Optional[bool] = None
    marketing: bool = False
    created_at: datetime = Field(default_factory=datetime.utcnow)
    updated_at: datetime = Field(default_factory=datetime.utcnow)
    class Settings:
        name = "users"


def user_has_valid_consent(user: User) -> bool:
    """True when user may access health features for the current policy version."""
    return bool(
        user.consent_given
        and user.data_usage is True
        and (user.consent_version or "") == CURRENT_CONSENT_VERSION
    )


class RevokedToken(Document):
    """Stores JWT IDs (jti) of revoked tokens until expiry. Used for logout / token blacklist."""
    jti: Annotated[str, Indexed(unique=True)]
    exp_at: datetime
    class Settings:
        name = "revoked_tokens"


class Questionnaire(Document):
    """Stores a user's completed health questionnaire."""

    timeline_reference_id: uuid.UUID = Field(default_factory=uuid.uuid4)
    user_id: uuid.UUID = Indexed()

    first_name: str
    last_name: str
    date_of_birth: str
    gender: GenderEnum
    email: str
    phone: Optional[str] = None

    existing_conditions: list[str] = Field(default_factory=list)
    allergies: str = ""
    current_medications: str = ""
    family_history: str = ""

    exercise_frequency: str
    diet_type: str
    smoking_status: str
    alcohol_consumption: str
    sleep_hours: Optional[str] = None
    stress_level: Optional[str] = None

    created_at: datetime = Field(default_factory=datetime.utcnow)
    updated_at: datetime = Field(default_factory=datetime.utcnow)

    class Settings:
        name = "questionnaires"


# --- API Schemas ---
class UserCreate(BaseModel):
    username: Annotated[str, StringConstraints(min_length=2, max_length=50)]
    name: Annotated[str, StringConstraints(min_length=2, max_length=50)]
    date_of_birth: date
    gender: GenderEnum
    phone: Annotated[str, StringConstraints(strip_whitespace=True, pattern=r'^\+?[0-9]{10,15}$')]
    password: str

    @field_validator('phone', mode='before')
    @classmethod
    def normalize_phone_value(cls, v: Any) -> Any:
        return normalize_phone(v)

    @field_validator('date_of_birth')
    @classmethod
    def validate_birth_date(cls, value: date) -> date:
        return validate_date_of_birth(value)

    @field_validator('password', mode='after')
    def password_complexity(cls, v: str) -> str:
        if len(v) < 8: raise ValueError('Password must be at least 8 characters long')
        if not any(char.isdigit() for char in v): raise ValueError('Password must contain at least one digit')
        if not any(char.isupper() for char in v): raise ValueError('Password must contain at least one uppercase letter')
        return v

class UserUpdate(BaseModel):
    name: Optional[Annotated[str, StringConstraints(min_length=2, max_length=50)]] = None
    date_of_birth: Optional[date] = None
    phone: Optional[Annotated[str, StringConstraints(strip_whitespace=True, pattern=r'^\+?[0-9]{10,15}$')]] = None

    @field_validator('phone', mode='before')
    @classmethod
    def normalize_phone_value(cls, v: Any) -> Any:
        return normalize_phone(v)

    @field_validator('date_of_birth')
    @classmethod
    def validate_birth_date(cls, value: Optional[date]) -> Optional[date]:
        return validate_date_of_birth(value) if value is not None else None

class UserLogin(BaseModel):
    username: str; password: str

class TokenRefresh(BaseModel):
    refresh_token: str


class LogoutRequest(BaseModel):
    refresh_token: str
    access_token: Optional[str] = None

class ForgotPasswordRequest(BaseModel):
    phoneOrEmail: str

class ForgotPasswordResponse(BaseModel):
    message: str

class UserResponse(BaseModel):
    id: uuid.UUID
    username: str
    name: str
    date_of_birth: Optional[date] = None
    age: Optional[int] = None
    gender: GenderEnum
    phone: str
    photo_url: Optional[str] = None
    consent_given: bool = False
    consent_version: Optional[str] = None
    data_usage: Optional[bool] = None
    marketing: bool = False
    class Config:
        from_attributes = True

    @model_validator(mode='before')
    @classmethod
    def derive_age(cls, value):
        if isinstance(value, User):
            data = value.model_dump()
        elif isinstance(value, dict):
            data = value.copy()
        else:
            return value

        date_of_birth = data.get('date_of_birth')
        if date_of_birth is not None:
            if isinstance(date_of_birth, str):
                date_of_birth = date.fromisoformat(date_of_birth)
            data['age'] = age_from_date_of_birth(date_of_birth)
        return data


class ConsentSubmit(BaseModel):
    consent_given: bool
    data_usage: bool
    marketing: bool = False
    version: str = CURRENT_CONSENT_VERSION

    @model_validator(mode="after")
    def validate_required_consents(self):
        if self.version != CURRENT_CONSENT_VERSION:
            raise ValueError(f"Consent version must be {CURRENT_CONSENT_VERSION}")
        if not self.consent_given or not self.data_usage:
            raise ValueError("Terms and data usage consent are required")
        return self


class ConsentStatusData(BaseModel):
    consent_given: bool
    version: str

class TokenResponse(BaseModel):
    access_token: str; refresh_token: str; token_type: str = "bearer"

class SignupResponse(BaseModel):
    user: UserResponse; tokens: TokenResponse

class QuestionnaireSubmit(BaseModel):
    firstName: str = Field(..., min_length=1, max_length=100)
    lastName: str = Field(..., min_length=1, max_length=100)
    dateOfBirth: date
    gender: GenderEnum
    email: str = Field(..., min_length=1, max_length=255)
    phone: Optional[str] = None

    existingConditions: list[str] = Field(default_factory=list)
    allergies: str = ""
    currentMedications: str = ""
    familyHistory: str = ""

    exerciseFrequency: str = Field(..., min_length=1)
    dietType: str = Field(..., min_length=1)
    smokingStatus: str = Field(..., min_length=1)
    alcoholConsumption: str = Field(..., min_length=1)
    sleepHours: Optional[str] = None
    stressLevel: Optional[str] = None

    @field_validator('dateOfBirth')
    @classmethod
    def validate_birth_date(cls, value: date) -> date:
        return validate_date_of_birth(value)
    


T = TypeVar('T')
class ErrorDetail(BaseModel):
   
    code: str
    message: str
    details: Optional[dict | list] = None

class ErrorResponse(BaseModel):
   
    success: bool = False
    error: ErrorDetail

class SuccessResponse(BaseModel, Generic[T]):
   
    success: bool = True
    data: T


# --- Health Risk Assessment Schemas ---
class BloodPressureTreatmentEnum(str, Enum):
    yes = "yes"
    no = "no"


class SmokingStatusEnum(str, Enum):
    current = "current"
    former = "former"
    never = "never"


class DiabetesStatusEnum(str, Enum):
    yes = "yes"
    no = "no"
    prediabetes = "prediabetes"


class RiskCategoryEnum(str, Enum):
    low = "low"
    moderate = "moderate"
    high = "high"
    very_high = "very_high"


class HealthRiskInput(BaseModel):
    """Input schema for health risk calculation based on simplified Framingham model."""

    age: Optional[int] = Field(None, ge=20, le=120, description="Derived from date of birth by the endpoint")
    date_of_birth: Optional[date] = None
    gender: GenderEnum = Field(
        ...,
        description="Biological sex for risk calculation"
    )
    total_cholesterol: float = Field(
        ..., 
        ge=100, 
        le=500,
        description="Total cholesterol in mg/dL (100-500)"
    )
    hdl_cholesterol: float = Field(
        ..., 
        ge=10, 
        le=150,
        description="HDL cholesterol in mg/dL (10-150)"
    )
    systolic_blood_pressure: int = Field(
        ..., 
        ge=70, 
        le=250,
        description="Systolic blood pressure in mmHg (70-250)"
    )
    blood_pressure_treatment: BloodPressureTreatmentEnum = Field(
        ...,
        description="Whether currently on blood pressure medication"
    )
    smoking_status: SmokingStatusEnum = Field(
        ...,
        description="Current smoking status"
    )
    diabetes_status: DiabetesStatusEnum = Field(
        ...,
        description="Diabetes status"
    )

    @field_validator('date_of_birth')
    @classmethod
    def validate_birth_date(cls, value: Optional[date]) -> Optional[date]:
        return validate_date_of_birth(value) if value is not None else None

    @field_validator('gender', mode='after')
    def validate_gender_for_risk(cls, v: GenderEnum) -> GenderEnum:
        if v in (GenderEnum.other, GenderEnum.na):
            raise ValueError(
                "Risk calculation requires biological sex (male or female). "
                "For 'other' or 'na', please select the closest biological match for accurate risk assessment."
            )
        return v

    @field_validator('hdl_cholesterol', mode='after')
    def validate_hdl_vs_total(cls, v: float, info) -> float:
        total = info.data.get('total_cholesterol')
        if total is not None and v >= total:
            raise ValueError("HDL cholesterol must be less than total cholesterol")
        return v


class RiskFactorBreakdown(BaseModel):
    """Breakdown of individual risk factor contributions."""
    
    age_factor: float = Field(..., description="Risk contribution from age")
    cholesterol_factor: float = Field(..., description="Risk contribution from cholesterol ratio")
    blood_pressure_factor: float = Field(..., description="Risk contribution from blood pressure")
    smoking_factor: float = Field(..., description="Risk contribution from smoking status")
    diabetes_factor: float = Field(..., description="Risk contribution from diabetes status")


class HealthRiskOutput(BaseModel):
    """Output schema for health risk calculation results."""
    
    risk_score: float = Field(
        ..., 
        ge=0, 
        le=100,
        description="10-year cardiovascular risk percentage (0-100)"
    )
    risk_category: RiskCategoryEnum = Field(
        ...,
        description="Risk category classification"
    )
    risk_category_description: str = Field(
        ...,
        description="Human-readable description of the risk category"
    )
    factor_breakdown: RiskFactorBreakdown = Field(
        ...,
        description="Breakdown of individual risk factor contributions"
    )
    recommendations: list[str] = Field(
        ...,
        description="Personalized health recommendations based on risk factors"
    )
    disclaimer: str = Field(
        default="This is an estimated risk score for educational purposes only. "
                "Please consult a healthcare professional for medical advice.",
        description="Medical disclaimer"
    )

class HealthRiskAssessment(Document):
    user_id: uuid.UUID = Indexed()
    result: HealthRiskOutput
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))

    class Settings:
        name = "health_risk_assessments"
class Prescription(Document):
    id: uuid.UUID = Field(default_factory=uuid.uuid4)
    user_id: uuid.UUID
    medication_name: str
    dosage: str
    frequency: str
    next_dose: Optional[datetime] = None
    archived: bool = False
    created_at: datetime = Field(default_factory=datetime.utcnow)
    updated_at: datetime = Field(default_factory=datetime.utcnow)
    archived_at: Optional[datetime] = None

    class Settings:
        name = "prescriptions"


class PrescriptionCreate(BaseModel):
    medication_name: str
    dosage: str
    frequency: str
    next_dose: Optional[datetime] = None

    @field_validator("medication_name", "dosage", "frequency")
    @classmethod
    def validate_required_text(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("This field cannot be blank")
        return value


class PrescriptionUpdate(BaseModel):
    medication_name: Optional[str] = None
    dosage: Optional[str] = None
    frequency: Optional[str] = None
    next_dose: Optional[datetime] = None

    @field_validator("medication_name", "dosage", "frequency", mode="before")
    @classmethod
    def validate_optional_text(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            raise ValueError("This field cannot be blank")

        if isinstance(value, str):
            value = value.strip()
            if not value:
                raise ValueError("This field cannot be blank")
        return value


class PrescriptionResponse(BaseModel):
    id: uuid.UUID
    medication_name: str
    dosage: str
    frequency: str
    next_dose: Optional[datetime] = None
    archived: bool = False
    created_at: datetime
    updated_at: datetime
    archived_at: Optional[datetime] = None

    class Config:
        from_attributes = True



class DoseStatus(str, Enum):
    taken = "taken"
    skipped = "skipped"


class MedicationDose(Document):
    id: uuid.UUID = Field(default_factory=uuid.uuid4)
    user_id: uuid.UUID
    prescription_id: uuid.UUID
    scheduled_date: date
    status: DoseStatus
    recorded_at: datetime = Field(
        default_factory=lambda: datetime.now(timezone.utc)
    )

    class Settings:
        name = "medication_doses"
        indexes = [
            IndexModel(
                [
                    ("user_id", 1),
                    ("prescription_id", 1),
                    ("scheduled_date", 1),
                ],
                unique=True,
            )
        ]


class MedicationDoseCreate(BaseModel):
    scheduled_date: date
    status: DoseStatus


class MedicationDoseResponse(BaseModel):
    id: uuid.UUID
    prescription_id: uuid.UUID
    scheduled_date: date
    status: DoseStatus
    recorded_at: datetime

    class Config:
        from_attributes = True

class CheckInFeeling(str, Enum):
    good = "good"
    okay = "okay"
    not_well = "not_well"


class DailyCheckIn(Document):
    """A user's daily wellness check-in."""

    id: uuid.UUID = Field(default_factory=uuid.uuid4)
    user_id: uuid.UUID
    check_in_date: date
    feeling: CheckInFeeling
    created_at: datetime = Field(
        default_factory=lambda: datetime.now(timezone.utc)
    )

    class Settings:
        name = "daily_check_ins"
        indexes = [
            IndexModel(
                [("user_id", 1), ("check_in_date", 1)],
                unique=True,
            )
        ]


class NextActionDismissal(Document):
    """Stores a user's dismissed dashboard next actions."""

    id: uuid.UUID = Field(default_factory=uuid.uuid4)
    user_id: uuid.UUID
    action_key: str = Field(min_length=1, max_length=100)
    dismissed_at: datetime = Field(
        default_factory=lambda: datetime.now(timezone.utc)
    )

    class Settings:
        name = "next_action_dismissals"
        indexes = [
            IndexModel(
                [("user_id", 1), ("action_key", 1)],
                unique=True,
            )
        ]


class HealthEventCategory(str, Enum):
    assessment = "assessment"
    measurement = "measurement"
    medication = "medication"
    symptom = "symptom"
    goal = "goal"
    note = "note"
    check_in = "check_in"


class HealthEventSource(str, Enum):
    health_risk_assessment = "health_risk_assessment"
    questionnaire = "questionnaire"
    manual_measurement = "manual_measurement"
    prescription = "prescription"
    medication_dose = "medication_dose"
    manual_symptom = "manual_symptom"
    user_goal = "user_goal"
    user_note = "user_note"
    daily_check_in = "daily_check_in"


HEALTH_EVENT_SOURCE_CATEGORIES = {
    HealthEventSource.health_risk_assessment: HealthEventCategory.assessment,
    HealthEventSource.questionnaire: HealthEventCategory.assessment,
    HealthEventSource.manual_measurement: HealthEventCategory.measurement,
    HealthEventSource.prescription: HealthEventCategory.medication,
    HealthEventSource.medication_dose: HealthEventCategory.medication,
    HealthEventSource.manual_symptom: HealthEventCategory.symptom,
    HealthEventSource.user_goal: HealthEventCategory.goal,
    HealthEventSource.user_note: HealthEventCategory.note,
    HealthEventSource.daily_check_in: HealthEventCategory.check_in,
}

HEALTH_EVENT_SOURCE_REFERENCE_TYPES = {
    HealthEventSource.health_risk_assessment: "health_risk_assessment",
    HealthEventSource.questionnaire: "questionnaire",
    HealthEventSource.manual_measurement: "measurement",
    HealthEventSource.prescription: "prescription",
    HealthEventSource.medication_dose: "medication_dose",
    HealthEventSource.manual_symptom: "symptom",
    HealthEventSource.user_goal: "goal",
    HealthEventSource.user_note: "note",
    HealthEventSource.daily_check_in: "daily_check_in",
}


class HealthEventReference(BaseModel):
    """Identifies the record containing the event's detailed information."""

    entity_type: str = Field(min_length=1, max_length=50)
    entity_id: uuid.UUID

def _validate_event_timestamp(value: datetime) -> datetime:
    """Require timezone-aware timestamps and normalize them to UTC."""
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError("occurred_at must include a timezone")
    return value.astimezone(timezone.utc)


def _validate_event_details(
    category: HealthEventCategory,
    source: HealthEventSource,
    detail_reference: HealthEventReference,
) -> None:
    """Validate that an event's category, source, and reference agree."""
    expected_category = HEALTH_EVENT_SOURCE_CATEGORIES[source]
    if category != expected_category:
        raise ValueError(
            f"Source '{source.value}' is not valid "
            f"for category '{category.value}'"
        )

    expected_reference_type = HEALTH_EVENT_SOURCE_REFERENCE_TYPES[source]
    if detail_reference.entity_type != expected_reference_type:
        raise ValueError(
            f"Source '{source.value}' requires a detail reference "
            f"of type '{expected_reference_type}'"
        )

class HealthEvent(Document):
    """Common, user-owned event record for the personal health timeline."""

    id: uuid.UUID = Field(default_factory=uuid.uuid4)
    user_id: uuid.UUID = Indexed()
    category: HealthEventCategory
    source: HealthEventSource
    occurred_at: datetime
    created_at: datetime = Field(
        default_factory=lambda: datetime.now(timezone.utc)
    )
    detail_reference: HealthEventReference

    @field_validator("occurred_at")
    @classmethod
    def validate_occurred_at(cls, value):
        return _validate_event_timestamp(value)

    @model_validator(mode="after")
    def validate_category_source(self):
        _validate_event_details(
            self.category,
            self.source,
            self.detail_reference,
        )
        return self

    class Settings:
        name = "health_events"
        indexes = [
            IndexModel([("user_id", 1), ("occurred_at", -1)])
        ]


class HealthEventCreate(BaseModel):
    """Validated event data; ownership comes from the authenticated user."""

    model_config = ConfigDict(extra="forbid")
    category: HealthEventCategory
    source: HealthEventSource
    occurred_at: datetime
    detail_reference: HealthEventReference

    @field_validator("occurred_at")
    @classmethod
    def validate_occurred_at(cls, value):
        return _validate_event_timestamp(value)

    @model_validator(mode="after")
    def validate_category_source(self):
        _validate_event_details(
            self.category,
            self.source,
            self.detail_reference,
        )
        return self


class HealthEventResponse(BaseModel):
    id: uuid.UUID
    category: HealthEventCategory
    source: HealthEventSource
    occurred_at: datetime
    created_at: datetime
    detail_reference: HealthEventReference

    model_config = ConfigDict(from_attributes=True)

class HealthTimelineResponse(BaseModel):
    events: list[HealthEventResponse]
    total: int = Field(..., ge=0)
    limit: int = Field(..., ge=1, le=100)
    offset: int = Field(..., ge=0)
    has_more: bool


# --- Connected-health integrations (#202) ---
class MeasurementType(str, Enum):
    heart_rate = "heart_rate"
    blood_pressure_systolic = "blood_pressure_systolic"
    blood_pressure_diastolic = "blood_pressure_diastolic"
    body_weight = "body_weight"
    blood_glucose = "blood_glucose"
    steps = "steps"


class ConnectionStatus(str, Enum):
    connected = "connected"
    disconnected = "disconnected"


class IntegrationConnection(Document):
    """A user's explicit, read-only permission for one provider to import the listed measurement types."""

    id: uuid.UUID = Field(default_factory=uuid.uuid4)
    user_id: uuid.UUID
    provider: str
    granted_types: list[MeasurementType]
    status: ConnectionStatus = ConnectionStatus.connected
    connected_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    disconnected_at: Optional[datetime] = None
    updated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))

    def allows(self, measurement_type: MeasurementType) -> bool:
        return (
            self.status == ConnectionStatus.connected
            and measurement_type in self.granted_types
        )

    class Settings:
        name = "integration_connections"
        indexes = [
            IndexModel([("user_id", 1), ("provider", 1)], unique=True),
        ]


class ImportedMeasurement(Document):
    """A single imported value. Provenance fields record where and when it came from."""

    id: uuid.UUID = Field(default_factory=uuid.uuid4)
    user_id: uuid.UUID
    connection_id: uuid.UUID
    provider: str
    source_record_id: Optional[str] = None
    measurement_type: MeasurementType
    value: float
    unit: str
    recorded_at: datetime
    imported_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))

    class Settings:
        name = "imported_measurements"
        indexes = [
            IndexModel([("user_id", 1), ("measurement_type", 1), ("recorded_at", -1)]),
            IndexModel([("user_id", 1), ("connection_id", 1)]),
        ]


class ImportedMeasurementResponse(BaseModel):
    id: uuid.UUID
    provider: str
    measurement_type: MeasurementType
    value: float
    unit: str
    recorded_at: datetime
    imported_at: datetime

    model_config = ConfigDict(from_attributes=True)


class IntegrationProviderInfo(BaseModel):
    id: str
    name: str
    supported_types: list[MeasurementType]
    limitations: str


class IntegrationProvidersData(BaseModel):
    enabled: bool
    providers: list[IntegrationProviderInfo]


class IntegrationConnectionCreate(BaseModel):
    provider: str
    granted_types: list[MeasurementType] = Field(min_length=1)

    @field_validator("granted_types")
    @classmethod
    def deduplicate_types(cls, value: list[MeasurementType]) -> list[MeasurementType]:
        return list(dict.fromkeys(value))


class IntegrationConnectionResponse(BaseModel):
    id: uuid.UUID
    provider: str
    granted_types: list[MeasurementType]
    status: ConnectionStatus
    connected_at: datetime
    disconnected_at: Optional[datetime] = None
    updated_at: datetime
    imported_count: int = 0

    class Config:
        from_attributes = True


class ConnectionDisconnectRequest(BaseModel):
    delete_imported_data: bool = False


class ConnectionActionResult(BaseModel):
    """Result of disconnecting a provider or deleting its imported data."""

    connection: IntegrationConnectionResponse
    deleted_count: int

class DailyCheckInCreate(BaseModel):
    """Validated input for a daily wellness check-in."""

    feeling: CheckInFeeling

    model_config = ConfigDict(extra="forbid")


class DailyCheckInResponse(BaseModel):
    """Daily check-in data returned to its owner."""

    id: uuid.UUID
    check_in_date: date
    feeling: CheckInFeeling
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class NextActionDismissalCreate(BaseModel):
    """Validated input for dismissing a dashboard next action."""

    action_key: Literal["complete_questionnaire"]

    model_config = ConfigDict(extra="forbid")


# --- Medication reminders ---
class MedicationReminder(Document):
    id: uuid.UUID = Field(default_factory=uuid.uuid4)
    user_id: uuid.UUID
    prescription_id: uuid.UUID
    reminder_time: str
    enabled: bool = False
    paused: bool = False
    created_at: datetime = Field(default_factory=datetime.utcnow)
    updated_at: datetime = Field(default_factory=datetime.utcnow)

    class Settings:
        name = "medication_reminders"
        indexes = [
            IndexModel(
                [
                    ("user_id", 1),
                    ("prescription_id", 1),
                ],
                unique=True,
            )
        ]


class MedicationReminderCreate(BaseModel):
    reminder_time: str

    @field_validator("reminder_time")
    @classmethod
    def validate_reminder_time(cls, value: str) -> str:
        import re

        if not re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d", value):
            raise ValueError("Reminder time must use HH:MM format")
        return value


class MedicationReminderUpdate(BaseModel):
    reminder_time: Optional[str] = None
    enabled: Optional[bool] = None
    paused: Optional[bool] = None

    @field_validator("reminder_time", mode="before")
    @classmethod
    def validate_reminder_time(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            raise ValueError("Reminder time cannot be null")

        import re

        if not re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d", value):
            raise ValueError("Reminder time must use HH:MM format")
        return value

    @field_validator("enabled", mode="before")
    @classmethod
    def validate_enabled(cls, value: Optional[bool]) -> Optional[bool]:
        if value is None:
            raise ValueError("Enabled cannot be null")
        return value

    @field_validator("paused", mode="before")
    @classmethod
    def validate_paused(cls, value: Optional[bool]) -> Optional[bool]:
        if value is None:
            raise ValueError("Paused cannot be null")
        return value


class MedicationReminderResponse(BaseModel):
    id: uuid.UUID
    prescription_id: uuid.UUID
    reminder_time: str
    enabled: bool
    paused: bool
    created_at: datetime
    updated_at: datetime

    class Config:
        from_attributes = True


# --- Goal Management Schemas (#184) ---
class GoalTypeEnum(str, Enum):
    steps = "steps"
    exercise = "exercise"
    water = "water"
    sleep = "sleep"
    medication = "medication"
    custom = "custom"


class GoalFrequencyEnum(str, Enum):
    daily = "daily"
    weekly = "weekly"
    monthly = "monthly"


class GoalStatusEnum(str, Enum):
    active = "active"
    paused = "paused"
    completed = "completed"
    archived = "archived"


class GoalDocument(Document):
    """Database model for user goals."""
    id: uuid.UUID = Field(default_factory=uuid.uuid4)
    user_id: uuid.UUID = Indexed()
    
    title: str = Field(min_length=1, max_length=100)
    goal_type: GoalTypeEnum
    target_value: float = Field(gt=0, description="Target value to achieve")
    unit: str = Field(min_length=1, max_length=20, description="e.g. steps, mins, ml, hours")
    frequency: GoalFrequencyEnum
    
    start_date: datetime = Field(default_factory=datetime.utcnow)
    end_date: Optional[datetime] = None
    
    current_value: float = Field(default=0.0, ge=0)
    status: GoalStatusEnum = GoalStatusEnum.active
    
    created_at: datetime = Field(default_factory=datetime.utcnow)
    updated_at: datetime = Field(default_factory=datetime.utcnow)

    class Settings:
        name = "goals"


class GoalCreate(BaseModel):
    """Schema for defining and creating a new goal."""
    title: str = Field(..., min_length=1, max_length=100)
    goal_type: GoalTypeEnum
    target_value: float = Field(..., gt=0)
    unit: str = Field(..., min_length=1, max_length=20)
    frequency: GoalFrequencyEnum
    start_date: Optional[datetime] = None
    end_date: Optional[datetime] = None

    @model_validator(mode="after")
    def validate_dates(self):
        if self.start_date and self.end_date and self.end_date < self.start_date:
            raise ValueError("end_date must be greater than or equal to start_date")
        return self


class GoalUpdate(BaseModel):
    """Schema for updating goal targets, rules, or status."""
    title: Optional[str] = Field(None, min_length=1, max_length=100)
    target_value: Optional[float] = Field(None, gt=0)
    unit: Optional[str] = Field(None, min_length=1, max_length=20)
    frequency: Optional[GoalFrequencyEnum] = None
    current_value: Optional[float] = Field(None, ge=0)
    status: Optional[GoalStatusEnum] = None
    end_date: Optional[datetime] = None


class GoalResponse(BaseModel):
    """Schema for returning goal details with completion status."""
    id: uuid.UUID
    user_id: uuid.UUID
    title: str
    goal_type: GoalTypeEnum
    target_value: float
    unit: str
    frequency: GoalFrequencyEnum
    start_date: datetime
    end_date: Optional[datetime] = None
    current_value: float = 0.0
    status: GoalStatusEnum = GoalStatusEnum.active
    is_completed: bool = False
    progress_percentage: float = 0.0
    created_at: datetime
    updated_at: datetime

    class Config:
        from_attributes = True

    @model_validator(mode="after")
    def compute_completion(self):
        if self.target_value and self.target_value > 0:
            val = self.current_value or 0.0
            pct = round((val / self.target_value) * 100, 1)
            self.progress_percentage = min(pct, 100.0)
            if val >= self.target_value:
                self.is_completed = True
        return self
