"""Resolve learning preferences across supported scopes."""

from typing import Any

from app.schemas.learning_preferences import (
    AvailabilityWindow,
    LearningPreferencesWrite,
)

PREFERENCE_FIELDS = (
    "available_time_windows",
    "preferred_session_duration",
    "preferred_learning_days_per_week",
    "preferred_sessions_per_week",
    "target_completion_date",
)


def intersect_availability(
    broader: list[AvailabilityWindow],
    narrower: list[AvailabilityWindow],
) -> list[AvailabilityWindow]:
    """Restrict availability to intervals common to both scopes."""
    intersections = []

    for broad_window in broader:
        for narrow_window in narrower:
            if broad_window.day_of_week != narrow_window.day_of_week:
                continue

            start = max(
                broad_window.start_time,
                narrow_window.start_time,
            )
            end = min(
                broad_window.end_time,
                narrow_window.end_time,
            )

            if start < end:
                intersections.append(
                    AvailabilityWindow(
                        day_of_week=broad_window.day_of_week,
                        start_time=start,
                        end_time=end,
                    )
                )

    return sorted(
        intersections,
        key=lambda window: (
            window.day_of_week,
            window.start_time,
        ),
    )


def resolve_preferences(
    learner: LearningPreferencesWrite | None = None,
    context: LearningPreferencesWrite | None = None,
    curriculum: LearningPreferencesWrite | None = None,
) -> dict[str, dict[str, Any]]:
    """Resolve effective preferences and their contributing scopes."""
    values = {field: None for field in PREFERENCE_FIELDS}
    sources = {field: None for field in PREFERENCE_FIELDS}

    scopes = (
        ("learner", learner),
        ("context", context),
        ("curriculum", curriculum),
    )

    for scope_name, preferences in scopes:
        if preferences is None:
            continue

        for field in PREFERENCE_FIELDS:
            value = getattr(preferences, field)

            if value is None:
                continue

            if field == "available_time_windows" and values[field] is not None:
                values[field] = intersect_availability(
                    values[field],
                    value,
                )
                sources[field].append(scope_name)

            else:
                values[field] = value
                sources[field] = [scope_name]

    return {
        "values": values,
        "sources": sources,
    }
