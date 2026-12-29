"""Client for Identity and Profile service authorization."""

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
    school_class_id: UUID | None = None
    can_manage_school_assignment: bool = False


class LearnerContextNotFoundError(Exception):
    """Learner or context does not exist or is not accessible."""


class LearnerContextAccessDeniedError(Exception):
    """Identity and Profile denied access."""


def resolve_learner_context(
    access_token: str,
    settings: IdentityProfileSettings,
    learner_id: UUID,
    context_id: UUID,
) -> VerifiedLearnerContext:
    """Verify current access to both learner and learning context."""
    base_url = settings.base_url.rstrip("/")
    learner_url = f"{base_url}/api/v1/learners/{learner_id}"

    def retrieve(url: str) -> dict:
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

    try:
        learner = LearnerReference.model_validate(retrieve(learner_url))
        context = LearningContextReference.model_validate(
            retrieve(f"{learner_url}/contexts/{context_id}")
        )
    except ValidationError:
        raise IdentityProfileUnavailableError() from None

    if (
        learner.learner_id != learner_id
        or context.learner_id != learner_id
        or context.context_id != context_id
    ):
        raise IdentityProfileUnavailableError("Learner context identity mismatch")

    return VerifiedLearnerContext(
        learner_id=learner_id,
        context_id=context_id,
        learner_status=learner.status,
        context_status=context.status,
        school_class_id=context.school_class_id,
    )


def resolve_school_learner_context(
    access_token: str,
    settings: IdentityProfileSettings,
    learner_id: UUID,
    context_id: UUID,
    school_id: UUID,
    class_id: UUID,
    role: Literal["teacher", "administrator"],
) -> VerifiedLearnerContext:
    """Authorize staff for this specific class and learner, not personal contexts."""
    base_url = settings.base_url.rstrip("/")
    url = (
        f"{base_url}/api/v1/schools/{school_id}/classes/{class_id}"
        f"/learners/{learner_id}/learning-context"
    )
    try:
        response = httpx2.get(
            url,
            params={"role": role},
            headers={"Authorization": f"Bearer {access_token}"},
            timeout=settings.timeout,
            follow_redirects=False,
            trust_env=False,
        )
    except httpx2.RequestError:
        raise IdentityProfileUnavailableError() from None

    match response.status_code:
        case 401:
            raise AccountAuthenticationError()
        case 403:
            raise LearnerContextAccessDeniedError()
        case 404:
            raise LearnerContextNotFoundError()
        case 200:
            try:
                data = response.json()
                if data is None:
                    raise LearnerContextNotFoundError()
                context = LearningContextReference.model_validate(data)
            except ValueError, ValidationError:
                raise IdentityProfileUnavailableError() from None
        case _:
            raise IdentityProfileUnavailableError()

    if (
        context.learner_id != learner_id
        or context.context_id != context_id
        or context.school_class_id != class_id
    ):
        raise LearnerContextNotFoundError()

    # The school endpoint independently checks the active learner and enrollment.
    return VerifiedLearnerContext(
        learner_id=learner_id,
        context_id=context_id,
        learner_status="active",
        context_status=context.status,
        school_class_id=class_id,
        can_manage_school_assignment=True,
    )
