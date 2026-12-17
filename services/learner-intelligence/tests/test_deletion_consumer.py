from contextlib import contextmanager
from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import Mock
from uuid import uuid4

import pytest

from app.schemas.deletion_event import DeletionRequestEvent
from app.workers.deletion_worker import handle_delivery


@pytest.mark.parametrize("failure", [False, True])
def test_deletion_acknowledgment(monkeypatch, failure):
    actions = []

    event = DeletionRequestEvent.model_validate(
        {
            "event_id": uuid4(),
            "event_type": "LearnerDeletionRequested",
            "schema_version": 1,
            "source": "identity-profile",
            "occurred_at": datetime.now(UTC),
            "data": {"learner_id": uuid4()},
        }
    )

    @contextmanager
    def transaction():
        yield
        actions.append("committed")

    @contextmanager
    def session_factory():
        yield SimpleNamespace(begin=transaction)

    def process(session, event):
        actions.append("processed")

        if failure:
            raise RuntimeError("Simulated failure")

    monkeypatch.setattr(
        "app.workers.deletion_worker.process_deletion_request",
        process,
    )

    channel = Mock()
    channel.basic_ack.side_effect = lambda **kwargs: actions.append("acknowledged")

    method = SimpleNamespace(
        routing_key="identity-profile.learner.deletion-requested",
        delivery_tag=1,
    )

    body = event.model_dump_json().encode()

    if failure:
        with pytest.raises(RuntimeError, match="Simulated failure"):
            handle_delivery(channel, method, body, session_factory)

        channel.basic_ack.assert_not_called()
        channel.basic_nack.assert_called_once_with(
            delivery_tag=1,
            requeue=True,
        )

        assert actions == ["processed"]

    else:
        handle_delivery(channel, method, body, session_factory)

        assert actions == [
            "processed",
            "committed",
            "acknowledged",
        ]

        channel.basic_nack.assert_not_called()
