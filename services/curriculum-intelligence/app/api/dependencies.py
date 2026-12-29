"""Shared API authorization dependencies."""

from typing import Annotated, Literal
from uuid import UUID

from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials

from app.core.config import IdentityProfileSettings
from app.core.security import (
    AuthenticatedIdentity,
    bearer_scheme,
    get_authenticated_identity,
)
from app.integrations.identity_profile import (
    AccountAuthenticationError,
    AccountInactiveError,
    AccountNotInitializedError,
    ActiveAccount,
    IdentityProfileUnavailableError,
    LearnerContextAccessDeniedError,
    LearnerContextNotFoundError,
    VerifiedLearnerContext,
    resolve_active_account,
    resolve_learner_context,
    resolve_school_learner_context,
)


def get_active_account(
    identity: Annotated[
        AuthenticatedIdentity,
        Depends(get_authenticated_identity),
    ],
    credentials: Annotated[
        HTTPAuthorizationCredentials | None,
        Depends(bearer_scheme),
    ],
) -> ActiveAccount:
    """Resolve an authenticated and active internal account."""
    if credentials is None:
        raise HTTPException(
            status_code=401,
            detail="Invalid or missing access token",
            headers={"WWW-Authenticate": "Bearer"},
        )

    try:
        return resolve_active_account(
            credentials.credentials,
            IdentityProfileSettings(),
        )

    except AccountAuthenticationError:
        raise HTTPException(
            status_code=401,
            detail="Invalid access token",
            headers={"WWW-Authenticate": "Bearer"},
        ) from None

    except AccountNotInitializedError:
        raise HTTPException(
            status_code=404,
            detail="Account has not been initialized",
        ) from None

    except AccountInactiveError:
        raise HTTPException(
            status_code=403,
            detail="Account is not active",
        ) from None

    except IdentityProfileUnavailableError:
        raise HTTPException(
            status_code=503,
            detail="Account authorization unavailable",
        ) from None


def get_verified_learner_context(
    learner_id: UUID,
    context_id: UUID,
    account: Annotated[ActiveAccount, Depends(get_active_account)],
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer_scheme)],
    school_id: UUID | None = None,
    class_id: UUID | None = None,
    role: Literal["teacher", "administrator"] | None = None,
) -> VerifiedLearnerContext:
    """Authorize the requested learner-context relationship."""
    if credentials is None:
        raise HTTPException(
            status_code=401,
            detail="Invalid or missing access token",
        )

    if any(value is not None for value in (school_id, class_id, role)) and not (
        school_id is not None and class_id is not None and role is not None
    ):
        raise HTTPException(status_code=422, detail="Complete school scope is required")

    try:
        if school_id is not None and class_id is not None and role is not None:
            return resolve_school_learner_context(
                credentials.credentials,
                IdentityProfileSettings(),
                learner_id,
                context_id,
                school_id,
                class_id,
                role,
            )
        return resolve_learner_context(
            credentials.credentials,
            IdentityProfileSettings(),
            learner_id,
            context_id,
        )

    except AccountAuthenticationError:
        raise HTTPException(
            status_code=401,
            detail="Invalid access token",
        ) from None

    except LearnerContextNotFoundError:
        raise HTTPException(
            status_code=404,
            detail="Learner context not found",
        ) from None

    except LearnerContextAccessDeniedError:
        raise HTTPException(
            status_code=403,
            detail="Learner context access denied",
        ) from None

    except IdentityProfileUnavailableError:
        raise HTTPException(
            status_code=503,
            detail="Learner context authorization unavailable",
        ) from None
