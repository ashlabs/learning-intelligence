"""Tests for learning preference validation and inheritance."""

from datetime import time

import pytest
from pydantic import ValidationError

from app.schemas.learning_preferences import LearningPreferencesWrite
from app.services.preference_resolution import resolve_preferences


def create_preferences(**values):
    """Construct validated learning preferences."""
    return LearningPreferencesWrite(**values)


def availability(start, end, day=1):
    """Construct a weekly availability window."""
    return {
        "day_of_week": day,
        "start_time": start,
        "end_time": end,
    }


def test_no_preferences():
    result = resolve_preferences()

    assert all(value is None for value in result["values"].values())


def test_learner_defaults():
    learner = create_preferences(
        preferred_session_duration=30,
        preferred_sessions_per_week=5,
    )

    result = resolve_preferences(learner=learner)

    assert result["values"]["preferred_session_duration"] == 30
    assert result["sources"]["preferred_session_duration"] == ["learner"]


def test_context_override():
    learner = create_preferences(
        preferred_session_duration=30,
        preferred_sessions_per_week=5,
    )
    context = create_preferences(
        preferred_session_duration=20,
    )

    result = resolve_preferences(learner, context)

    assert result["values"]["preferred_session_duration"] == 20
    assert result["values"]["preferred_sessions_per_week"] == 5
    assert result["sources"]["preferred_session_duration"] == ["context"]


def test_curriculum_override():
    learner = create_preferences(
        preferred_session_duration=30,
    )
    context = create_preferences(
        preferred_session_duration=20,
    )
    curriculum = create_preferences(
        preferred_session_duration=15,
    )

    result = resolve_preferences(learner, context, curriculum)

    assert result["values"]["preferred_session_duration"] == 15
    assert result["sources"]["preferred_session_duration"] == ["curriculum"]


def test_minute_level_availability():
    learner = create_preferences(
        available_time_windows=[
            availability("13:45", "14:30"),
        ],
    )

    result = resolve_preferences(learner=learner)
    window = result["values"]["available_time_windows"][0]

    assert window.start_time == time(13, 45)
    assert window.end_time == time(14, 30)


def test_availability_intersection():
    learner = create_preferences(
        available_time_windows=[
            availability("16:00", "19:00"),
        ],
    )
    context = create_preferences(
        available_time_windows=[
            availability("17:15", "20:00"),
        ],
    )

    result = resolve_preferences(learner, context)
    window = result["values"]["available_time_windows"][0]

    assert window.start_time == time(17, 15)
    assert window.end_time == time(19, 0)
    assert result["sources"]["available_time_windows"] == ["learner", "context"]


def test_non_overlapping_availability():
    learner = create_preferences(
        available_time_windows=[
            availability("09:00", "10:00"),
        ],
    )
    context = create_preferences(
        available_time_windows=[
            availability("11:00", "12:00"),
        ],
    )

    result = resolve_preferences(learner, context)

    assert result["values"]["available_time_windows"] == []


def test_empty_availability_is_preserved():
    learner = create_preferences(
        available_time_windows=[],
    )
    context = create_preferences(
        available_time_windows=[
            availability("09:00", "10:00"),
        ],
    )

    result = resolve_preferences(learner, context)

    assert result["values"]["available_time_windows"] == []


def test_availability_inheritance():
    learner = create_preferences(
        available_time_windows=[
            availability("13:45", "14:30"),
        ],
    )
    context = create_preferences(
        preferred_session_duration=25,
    )

    result = resolve_preferences(learner, context)

    assert len(result["values"]["available_time_windows"]) == 1
    assert result["sources"]["available_time_windows"] == ["learner"]


@pytest.mark.parametrize(
    "windows",
    [
        [availability("14:00", "13:00")],
        [availability("14:00", "14:00")],
        [availability("14:00", "15:00", day=8)],
        [
            availability("13:45", "14:30"),
            availability("14:15", "15:00"),
        ],
    ],
    ids=[
        "reversed-window",
        "zero-duration",
        "invalid-day",
        "overlapping-windows",
    ],
)
def test_invalid_availability(windows):
    with pytest.raises(ValidationError):
        create_preferences(available_time_windows=windows)


@pytest.mark.parametrize(
    "values",
    [
        {"preferred_session_duration": 0},
        {"preferred_learning_days_per_week": 8},
        {"preferred_sessions_per_week": -1},
    ],
)
def test_invalid_preferences(values):
    with pytest.raises(ValidationError):
        create_preferences(**values)


def test_multiple_sessions_per_day_supported():
    preferences = create_preferences(
        preferred_sessions_per_week=10,
    )

    assert preferences.preferred_sessions_per_week == 10


def test_adjacent_availability_windows():
    preferences = create_preferences(
        available_time_windows=[
            availability("13:45", "14:30"),
            availability("14:30", "15:15"),
        ],
    )

    assert len(preferences.available_time_windows) == 2
