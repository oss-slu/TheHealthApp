"""Goal definitions (#184): validation, periods, and completion rules."""

import uuid
from datetime import date, datetime, timezone

import pytest
from beanie import init_beanie
from pydantic import ValidationError
from pymongo import AsyncMongoClient

from src.models import (
    GoalCreate,
    GoalDocument,
    GoalFrequencyEnum,
    GoalResponse,
    GoalStatusEnum,
    GoalTypeEnum,
    GoalUpdate,
    goal_period_bounds,
    goal_progress_percentage,
)


def make_goal(**overrides) -> GoalCreate:
    values = {
        "title": "Walk 10,000 steps",
        "goal_type": "steps",
        "target_value": 10000,
        "frequency": "daily",
    }
    values.update(overrides)
    return GoalCreate(**values)


def make_response(current_value: float, target_value: float = 2000) -> GoalResponse:
    now = datetime.now(timezone.utc)
    return GoalResponse(
        id=uuid.uuid4(),
        title="Drink water",
        goal_type=GoalTypeEnum.water,
        target_value=target_value,
        unit="ml",
        frequency=GoalFrequencyEnum.daily,
        start_date=date(2026, 1, 1),
        current_value=current_value,
        status=GoalStatusEnum.active,
        created_at=now,
        updated_at=now,
    )


# --- Creating goals ---


def test_valid_goal_gets_the_unit_for_its_type():
    goal = make_goal(start_date="2026-01-01", end_date="2026-01-31")

    assert goal.unit == "steps"
    assert goal.title == "Walk 10,000 steps"
    assert goal.start_date == date(2026, 1, 1)
    assert goal.end_date == date(2026, 1, 31)


def test_title_is_trimmed():
    assert make_goal(title="  Walk more  ").title == "Walk more"


@pytest.mark.parametrize("title", ["", "   ", "x" * 101])
def test_blank_or_long_title_is_rejected(title):
    with pytest.raises(ValidationError):
        make_goal(title=title)


@pytest.mark.parametrize("target", [0, -5, float("inf"), float("nan")])
def test_target_must_be_a_positive_finite_number(target):
    with pytest.raises(ValidationError):
        make_goal(target_value=target)


def test_built_in_type_rejects_another_unit():
    with pytest.raises(ValidationError, match="steps goals are measured in steps"):
        make_goal(unit="ml")


def test_built_in_type_accepts_its_own_unit():
    assert make_goal(goal_type="sleep", unit="hours", target_value=8).unit == "hours"


def test_custom_goal_requires_a_unit():
    with pytest.raises(ValidationError, match="Custom goals must name a unit"):
        make_goal(goal_type="custom", title="Read", target_value=20)

    goal = make_goal(goal_type="custom", title="Read", target_value=20, unit=" pages ")
    assert goal.unit == "pages"


@pytest.mark.parametrize(
    ("goal_type", "frequency", "allowed", "too_high"),
    [
        ("sleep", "daily", 24, 25),
        ("sleep", "weekly", 168, 169),
        ("steps", "monthly", 3_100_000, 3_100_001),
    ],
)
def test_target_limit_scales_with_frequency(goal_type, frequency, allowed, too_high):
    make_goal(goal_type=goal_type, frequency=frequency, target_value=allowed)
    with pytest.raises(ValidationError, match="cannot exceed"):
        make_goal(goal_type=goal_type, frequency=frequency, target_value=too_high)


def test_end_date_before_start_date_is_rejected():
    with pytest.raises(ValidationError, match="end_date must be on or after start_date"):
        make_goal(start_date="2026-02-01", end_date="2026-01-31")


def test_same_start_and_end_date_is_allowed():
    goal = make_goal(start_date="2026-02-01", end_date="2026-02-01")
    assert goal.start_date == goal.end_date


def test_timestamps_are_not_accepted_as_dates():
    # Mixed naive and aware datetimes used to raise a TypeError (a 500).
    with pytest.raises(ValidationError):
        make_goal(start_date="2026-01-02T00:00:00", end_date="2026-01-01T00:00:00Z")


def test_unknown_fields_are_rejected():
    with pytest.raises(ValidationError):
        make_goal(user_id=str(uuid.uuid4()))


# --- Updating goals ---


def test_update_rejects_null_for_required_fields():
    with pytest.raises(ValidationError, match="status, title cannot be null"):
        GoalUpdate(title=None, status=None)


def test_update_can_clear_the_end_date():
    update = GoalUpdate(end_date=None)
    assert update.model_dump(exclude_unset=True) == {"end_date": None}


def test_update_rejects_end_date_before_start_date():
    with pytest.raises(ValidationError):
        GoalUpdate(start_date="2026-03-01", end_date="2026-02-01")


# --- Periods and completion ---


@pytest.mark.parametrize(
    ("frequency", "on", "expected"),
    [
        ("daily", date(2026, 12, 7), (date(2026, 12, 7), date(2026, 12, 7))),
        # 2026-12-09 is a Wednesday; weeks run Monday to Sunday.
        ("weekly", date(2026, 12, 9), (date(2026, 12, 7), date(2026, 12, 13))),
        ("monthly", date(2026, 12, 31), (date(2026, 12, 1), date(2026, 12, 31))),
        ("monthly", date(2028, 2, 10), (date(2028, 2, 1), date(2028, 2, 29))),
    ],
)
def test_goal_period_bounds(frequency, on, expected):
    assert goal_period_bounds(GoalFrequencyEnum(frequency), on) == expected


def test_half_way_progress():
    response = make_response(current_value=1000)
    assert response.progress_percentage == 50
    assert response.target_met is False


def test_progress_never_shows_100_before_the_target_is_met():
    response = make_response(current_value=1999.5)
    assert response.progress_percentage == 99
    assert response.target_met is False


def test_meeting_or_passing_the_target():
    exact = make_response(current_value=2000)
    over = make_response(current_value=2500)
    assert (exact.progress_percentage, exact.target_met) == (100, True)
    assert (over.progress_percentage, over.target_met) == (100, True)


def test_no_progress():
    assert goal_progress_percentage(0, 30) == 0
    assert make_response(current_value=0).target_met is False


def test_response_includes_computed_fields():
    data = make_response(current_value=500).model_dump(mode="json")
    assert data["progress_percentage"] == 25
    assert data["target_met"] is False
    assert data["start_date"] == "2026-01-01"


def test_document_requires_an_owner():
    with pytest.raises(ValidationError):
        GoalDocument(
            title="Walk",
            goal_type=GoalTypeEnum.steps,
            target_value=10000,
            unit="steps",
            frequency=GoalFrequencyEnum.daily,
            start_date=date(2026, 1, 1),
        )


# --- Storage (needs MongoDB, as in CI) ---


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.fixture
async def test_db():
    client = AsyncMongoClient("mongodb://localhost:27017", uuidRepresentation="standard")
    database = client["healthapp_test"]
    await init_beanie(database=database, document_models=[GoalDocument])
    yield database
    await database.client.drop_database("healthapp_test")
    await client.close()


@pytest.mark.anyio
async def test_goal_round_trips_through_the_database(test_db):
    user_id = uuid.uuid4()
    goal = make_goal(start_date="2026-01-01", end_date="2026-03-31")
    document = GoalDocument(user_id=user_id, **goal.model_dump())
    await document.insert()

    stored = await GoalDocument.get(document.id)

    assert stored.user_id == user_id
    assert stored.start_date == date(2026, 1, 1)
    assert stored.end_date == date(2026, 3, 31)
    assert stored.unit == "steps"
    assert stored.status == GoalStatusEnum.active

    response = GoalResponse.model_validate(stored)
    assert response.progress_percentage == 0
    assert response.target_met is False
