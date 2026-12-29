"""School-scoped context authorization must match the verified identity response."""

from uuid import uuid4

import pytest

from app.core.config import IdentityProfileSettings
from app.integrations import identity_profile
from app.integrations.identity_profile import (
    LearnerContextNotFoundError,
    resolve_school_learner_context,
)


def test_school_scope_is_verified_and_context_ids_must_match(monkeypatch):
    school_id, class_id, learner_id, context_id = (uuid4() for _ in range(4))
    data = {
        "learner_id": str(learner_id),
        "context_id": str(context_id),
        "school_class_id": str(class_id),
        "status": "active",
    }

    class Response:
        status_code = 200

        def json(self):
            return data

    def get(url, **kwargs):
        assert url.endswith(
            f"/schools/{school_id}/classes/{class_id}/learners/{learner_id}/learning-context"
        )
        assert kwargs["params"] == {"role": "teacher"}
        assert kwargs["headers"] == {"Authorization": "Bearer test-token"}
        return Response()

    monkeypatch.setattr(identity_profile.httpx2, "get", get)

    def resolve():
        return resolve_school_learner_context(
            "test-token", IdentityProfileSettings(), learner_id, context_id,
            school_id, class_id, "teacher",
        )

    context = resolve()
    assert context.can_manage_school_assignment
    assert context.school_class_id == class_id

    for field in ("learner_id", "context_id", "school_class_id"):
        previous = data[field]
        data[field] = str(uuid4())
        with pytest.raises(LearnerContextNotFoundError):
            resolve()
        data[field] = previous

    Response.status_code = 404
    with pytest.raises(LearnerContextNotFoundError):
        resolve()
