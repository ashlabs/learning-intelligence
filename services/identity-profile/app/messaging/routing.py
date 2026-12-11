"""Routing keys for Identity and Profile domain events."""

from app.schemas.events import EventType

EVENT_ROUTING_KEYS: dict[EventType, str] = {
    EventType.LEARNER_CREATED: "identity-profile.learner.created",
    EventType.LEARNER_ARCHIVED: "identity-profile.learner.archived",
    EventType.LEARNER_RESTORED: "identity-profile.learner.restored",
    EventType.LEARNER_ACCESS_REVOKED: "identity-profile.learner-access.revoked",
    EventType.LEARNING_CONTEXT_ARCHIVED: "identity-profile.context.archived",
    EventType.LEARNING_CONTEXT_RESTORED: "identity-profile.context.restored",
    EventType.LEARNING_PREFERENCES_UPDATED: "identity-profile.preferences.updated",
    EventType.LEARNER_DELETION_REQUESTED: "identity-profile.learner.deletion-requested",
    EventType.LEARNING_CONTEXT_DELETION_REQUESTED: "identity-profile.context.deletion-requested",
}
