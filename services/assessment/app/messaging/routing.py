"""Routing keys for Assessment domain events."""

from app.schemas.events import EventType

EVENT_ROUTING_KEYS = {
    EventType.LEARNER_DATA_DELETION_COMPLETED: "assessment.learner.deletion-completed",
    EventType.LEARNING_CONTEXT_DATA_DELETION_COMPLETED: "assessment.context.deletion-completed",
}
