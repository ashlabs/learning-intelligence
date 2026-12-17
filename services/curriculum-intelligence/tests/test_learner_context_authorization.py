from unittest.mock import Mock
from uuid import uuid4

import pytest

from app.core.config import IdentityProfileSettings
from app.integrations.identity_profile import (
    AccountAuthenticationError,
    IdentityProfileUnavailableError,
    LearnerContextAccessDeniedError,
    LearnerContextNotFoundError,
    resolve_learner_context,
)


@pytest.fixture
def identity_data():
    learner_id = uuid4()
    context_id = uuid4()

    learner = {
        "learner_id": str(learner_id),
        "status": "active",
    }
    context = {
        "learner_id": str(learner_id),
        "context_id": str(context_id),
        "status": "active",
    }

    return learner_id, context_id, learner, context


def response(status_code, payload=None):
    result = Mock()
    result.status_code = status_code
    result.json.return_value = payload
    return result


def test_authorized_learner_context(monkeypatch, identity_data):
    learner_id, context_id, learner, context = identity_data

    client = Mock(side_effect=[response(200, learner), response(200, context)])
    monkeypatch.setattr("app.integrations.identity_profile.httpx2.get", client)

    result = resolve_learner_context(
        "test-token",
        IdentityProfileSettings(),
        learner_id,
        context_id,
    )

    assert result.learner_id == learner_id
    assert result.context_id == context_id
    assert result.learner_status == "active"
    assert result.context_status == "active"
    assert client.call_count == 2

    for call in client.call_args_list:
        assert call.kwargs["headers"] == {"Authorization": "Bearer test-token"}


@pytest.mark.parametrize("failure_step", [0, 1])
@pytest.mark.parametrize(
    ("status_code", "expected_error"),
    [
        (401, AccountAuthenticationError),
        (403, LearnerContextAccessDeniedError),
        (404, LearnerContextNotFoundError),
        (503, IdentityProfileUnavailableError),
    ],
)
def test_authorization_failures(
    monkeypatch, identity_data, failure_step, status_code, expected_error
):
    learner_id, context_id, learner, context = identity_data

    responses = [response(200, learner), response(200, context)]
    responses[failure_step] = response(status_code)

    client = Mock(side_effect=responses)
    monkeypatch.setattr("app.integrations.identity_profile.httpx2.get", client)

    with pytest.raises(expected_error):
        resolve_learner_context(
            "test-token",
            IdentityProfileSettings(),
            learner_id,
            context_id,
        )

    assert client.call_count == failure_step + 1


@pytest.mark.parametrize("mismatch_field", ["learner_id", "context_id"])
def test_context_identity_mismatch(monkeypatch, identity_data, mismatch_field):
    learner_id, context_id, learner, context = identity_data

    context[mismatch_field] = str(uuid4())

    monkeypatch.setattr(
        "app.integrations.identity_profile.httpx2.get",
        Mock(side_effect=[response(200, learner), response(200, context)]),
    )

    with pytest.raises(IdentityProfileUnavailableError):
        resolve_learner_context(
            "test-token",
            IdentityProfileSettings(),
            learner_id,
            context_id,
        )


def test_invalid_upstream_response(monkeypatch, identity_data):
    learner_id, context_id, _, _ = identity_data

    monkeypatch.setattr(
        "app.integrations.identity_profile.httpx2.get",
        Mock(return_value=response(200, {"invalid": "response"})),
    )

    with pytest.raises(IdentityProfileUnavailableError):
        resolve_learner_context(
            "test-token",
            IdentityProfileSettings(),
            learner_id,
            context_id,
        )
