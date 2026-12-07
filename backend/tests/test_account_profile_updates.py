"""Regression coverage for profile updates by current and legacy (age-only) users."""

import uuid
from datetime import date, datetime, timezone

import pytest
from beanie import init_beanie
from httpx import ASGITransport, AsyncClient
from pymongo import AsyncMongoClient

from src.main import app, create_access_token
from src.models import (
    CURRENT_CONSENT_VERSION,
    GenderEnum,
    RevokedToken,
    User,
    age_from_date_of_birth,
)


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.fixture
async def test_db():
    client = AsyncMongoClient("mongodb://localhost:27017", uuidRepresentation="standard")
    database = client["healthapp_test"]

    await init_beanie(database=database, document_models=[User, RevokedToken])

    yield database

    await database.client.drop_database("healthapp_test")
    await client.close()


def make_legacy_user() -> User:
    """A user created before date of birth was collected: age only, no DOB."""
    return User(
        id=uuid.uuid4(),
        username=f"legacy-{uuid.uuid4().hex[:8]}",
        name="Legacy User",
        date_of_birth=None,
        age=45,
        gender=GenderEnum.na,
        phone="5552223333",
        password_hash="test-password-hash",
        consent_given=True,
        data_usage=True,
        consent_version=CURRENT_CONSENT_VERSION,
        consent_timestamp=datetime.now(timezone.utc),
    )


async def patch_profile(user: User, payload: dict):
    headers = {"Authorization": f"Bearer {create_access_token(str(user.id))}"}
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        return await client.patch("/api/v1/users/me", headers=headers, json=payload)


@pytest.mark.anyio
async def test_legacy_user_can_update_name_without_adding_date_of_birth(test_db):
    user = make_legacy_user()
    await user.insert()

    res = await patch_profile(user, {"name": "Renamed Legacy"})

    assert res.status_code == 200
    data = res.json()["data"]
    assert data["name"] == "Renamed Legacy"
    assert data["date_of_birth"] is None
    assert data["age"] == 45

    reloaded = await User.get(user.id)
    assert reloaded.age == 45
    assert reloaded.date_of_birth is None


@pytest.mark.anyio
async def test_legacy_user_adding_date_of_birth_replaces_stored_age(test_db):
    user = make_legacy_user()
    await user.insert()

    res = await patch_profile(user, {"date_of_birth": "1980-06-15"})

    assert res.status_code == 200
    data = res.json()["data"]
    assert data["date_of_birth"] == "1980-06-15"
    assert data["age"] == age_from_date_of_birth(date(1980, 6, 15))

    reloaded = await User.get(user.id)
    assert reloaded.date_of_birth == date(1980, 6, 15)
    assert reloaded.age is None


@pytest.mark.anyio
@pytest.mark.parametrize("date_of_birth", ["2100-01-01", "not-a-date", ""])
async def test_profile_update_rejects_invalid_date_of_birth(test_db, date_of_birth):
    user = make_legacy_user()
    await user.insert()

    res = await patch_profile(user, {"date_of_birth": date_of_birth})

    assert res.status_code == 422
    reloaded = await User.get(user.id)
    assert reloaded.date_of_birth is None
    assert reloaded.age == 45


@pytest.mark.anyio
async def test_profile_update_rejects_date_of_birth_for_under_13(test_db):
    user = make_legacy_user()
    await user.insert()
    today = date.today()
    too_young = date(today.year - 12, today.month, min(today.day, 28))

    res = await patch_profile(user, {"date_of_birth": too_young.isoformat()})

    assert res.status_code == 422
    assert (await User.get(user.id)).date_of_birth is None
