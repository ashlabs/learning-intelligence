"""Client for Identity and Profile service authorization."""

from dataclasses import dataclass
from typing import Literal
from uuid import UUID

import httpx2
from pydantic import BaseModel, ValidationError

from app.core.config import IdentityProfileSettings


class ActiveAccount(BaseModel):
    """Verified active account returned by Identity and Profile."""

    account_id: UUID
    status: Literal["active"]


class AccountNotInitializedError(Exception):
    """The authenticated account has not been initialized."""


class AccountInactiveError(Exception):
    """The authenticated account is not active."""


class AccountAuthenticationError(Exception):
    """Identity and Profile rejected the access token."""


class IdentityProfileUnavailableError(Exception):
    """Account authorization could not be verified."""


def resolve_active_account(
    access_token: str,
    settings: IdentityProfileSettings,
) -> ActiveAccount:
    """Resolve an active account through the service API."""
    url = f"{settings.base_url.rstrip('/')}/api/v1/accounts/me"

    try:
        response = httpx2.get(
            url,
            headers={
                "Authorization": f"Bearer {access_token}",
            },
            timeout=settings.timeout,
            follow_redirects=False,
            trust_env=False,
        )

    except httpx2.RequestError:
        raise IdentityProfileUnavailableError("Identity and Profile service unavailable") from None

    match response.status_code:
        case 401:
            raise AccountAuthenticationError()
        case 403:
            raise AccountInactiveError()
        case 404:
            raise AccountNotInitializedError()
        case 200:
            try:
                return ActiveAccount.model_validate(response.json())
            except ValueError, ValidationError:
                raise IdentityProfileUnavailableError("Invalid account response") from None
        case _:
            raise IdentityProfileUnavailableError("Account authorization could not be verified")


class LearnerReference(BaseModel):
    """Verified learner identity and lifecycle status."""

    learner_id: UUID
    status: Literal["active", "archived"]


class LearningContextReference(BaseModel):
    """Verified learning context identity and lifecycle status."""

    context_id: UUID
    learner_id: UUID
    school_class_id: UUID | None = None
    status: Literal["active", "archived"]


class VerifiedLearnerContext(BaseModel):
    """Authorized learner-context relationship."""

    learner_id: UUID
    context_id: UUID
    learner_status: Literal["active", "archived"]
    context_status: Literal["active", "archived"]


class LearnerContextNotFoundError(Exception):
    """Learner or context does not exist or is not accessible."""


class LearnerContextAccessDeniedError(Exception):
    """Identity and Profile denied access."""


def _retrieve_authorized_resource(
    access_token: str,
    settings: IdentityProfileSettings,
    url: str,
) -> dict:
    try:
        response = httpx2.get(
            url,
            headers={"Authorization": f"Bearer {access_token}"},
            timeout=settings.timeout,
            follow_redirects=False,
            trust_env=False,
        )
    except httpx2.RequestError:
        raise IdentityProfileUnavailableError() from None

    match response.status_code:
        case 200:
            try:
                return response.json()
            except ValueError:
                raise IdentityProfileUnavailableError() from None
        case 401:
            raise AccountAuthenticationError()
        case 403:
            raise LearnerContextAccessDeniedError()
        case 404:
            raise LearnerContextNotFoundError()
        case _:
            raise IdentityProfileUnavailableError()


def resolve_learner(
    access_token: str,
    settings: IdentityProfileSettings,
    learner_id: UUID,
) -> LearnerReference:
    """Verify current access to a learner."""
    url = f"{settings.base_url.rstrip('/')}/api/v1/learners/{learner_id}"

    try:
        learner = LearnerReference.model_validate(
            _retrieve_authorized_resource(access_token, settings, url)
        )
    except ValidationError:
        raise IdentityProfileUnavailableError() from None

    if learner.learner_id != learner_id:
        raise IdentityProfileUnavailableError("Learner identity mismatch")

    return learner


def resolve_learner_context(
    access_token: str,
    settings: IdentityProfileSettings,
    learner_id: UUID,
    context_id: UUID,
) -> VerifiedLearnerContext:
    """Verify current access to both learner and learning context."""
    learner = resolve_learner(access_token, settings, learner_id)

    url = f"{settings.base_url.rstrip('/')}/api/v1/learners/{learner_id}/contexts/{context_id}"

    try:
        context = LearningContextReference.model_validate(
            _retrieve_authorized_resource(access_token, settings, url)
        )
    except ValidationError:
        raise IdentityProfileUnavailableError() from None

    if context.learner_id != learner_id or context.context_id != context_id:
        raise IdentityProfileUnavailableError("Learner context identity mismatch")

    return VerifiedLearnerContext(
        learner_id=learner_id,
        context_id=context_id,
        learner_status=learner.status,
        context_status=context.status,
    )


@dataclass(frozen=True)
class SchoolProgressScope:
    school_id: UUID
    class_id: UUID
    role: Literal["teacher", "administrator"]


def resolve_school_learner_context(
    access_token: str,
    settings: IdentityProfileSettings,
    learner_id: UUID,
    context_id: UUID,
    scope: SchoolProgressScope,
) -> VerifiedLearnerContext:
    """Authorize a read of the learner's actual class context, not personal contexts."""
    url = (
        f"{settings.base_url.rstrip('/')}/api/v1/schools/{scope.school_id}"
        f"/classes/{scope.class_id}/learners/{learner_id}/learning-context?role={scope.role}"
    )
    data = _retrieve_authorized_resource(access_token, settings, url)
    if data is None:
        raise LearnerContextNotFoundError()
    try:
        context = LearningContextReference.model_validate(data)
    except ValidationError:
        raise IdentityProfileUnavailableError() from None

    if (
        context.learner_id != learner_id
        or context.context_id != context_id
        or context.school_class_id != scope.class_id
        or context.status != "active"
    ):
        raise LearnerContextNotFoundError()

    # Identity checks the active learner, enrollment, institution and staff role.
    return VerifiedLearnerContext(
        learner_id=learner_id,
        context_id=context_id,
        learner_status="active",
        context_status=context.status,
    )
