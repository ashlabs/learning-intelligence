"""Routing keys for Learner Intelligence domain events."""

from app.schemas.events import EventType

EVENT_ROUTING_KEYS: dict[EventType, str] = {
    EventType.LEARNER_SKILL_STATE_UPDATED: ("learner-intelligence.skill-state.updated"),
    EventType.LEARNER_DATA_DELETION_COMPLETED: ("learner-intelligence.learner.deletion-completed"),
    EventType.LEARNING_CONTEXT_DATA_DELETION_COMPLETED: (
        "learner-intelligence.context.deletion-completed"
    ),
}
