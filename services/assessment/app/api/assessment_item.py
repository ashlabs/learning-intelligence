"""Instructor assessment item authoring endpoints."""

from contextlib import contextmanager
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import and_, func, or_, select
from sqlalchemy.orm import Session

from app.api.dependencies import get_active_account, get_user_access_token
from app.core.config import CurriculumIntelligenceSettings
from app.database.dependencies import get_database_session
from app.integrations.curriculum_intelligence import (
    CurriculumIntegrationError,
    resolve_authoring_context,
    retrieve_published_curriculum,
)
from app.integrations.identity_profile import ActiveAccount
from app.models.assessment_item import (
    AssessmentItem,
    ItemOrigin,
    ItemStatus,
)
from app.schemas.assessment_item import (
    AssessmentItemAuthorResponse,
    AssessmentItemDraft,
    AssessmentItemListResponse,
)
from app.services.answer_access import (
    lock_answer_access,
    record_answer_access,
)
from app.services.item_admission import (
    ItemNotFoundError,
    ItemScopeError,
    ItemStateError,
    create_item_draft,
    retire_item,
    revise_item_draft,
    verify_item_draft,
)

router = APIRouter(
    prefix="/api/v1/assessment-items",
    tags=["Assessment Item Authoring"],
)

DatabaseSession = Annotated[Session, Depends(get_database_session)]
AuthorizedAccount = Annotated[ActiveAccount, Depends(get_active_account)]
AccessToken = Annotated[str, Depends(get_user_access_token)]


@contextmanager
def _item_errors():
    try:
        yield
    except CurriculumIntegrationError as error:
        raise HTTPException(error.status_code, detail=str(error)) from None
    except ItemNotFoundError as error:
        raise HTTPException(404, detail=str(error)) from None
    except ItemScopeError as error:
        raise HTTPException(422, detail=str(error)) from None
    except ItemStateError as error:
        raise HTTPException(409, detail=str(error)) from None


def _author_bank_visible():
    return or_(
        AssessmentItem.origin == ItemOrigin.INSTRUCTOR_PROVIDED,
        and_(
            AssessmentItem.origin == ItemOrigin.AI_GENERATED,
            AssessmentItem.status.in_(
                [
                    ItemStatus.VALIDATED,
                    ItemStatus.RETIRED,
                ]
            ),
        ),
    )


def _owned_item(
    session: Session,
    item_id: UUID,
    account_id: UUID,
) -> AssessmentItem:
    item = session.scalar(
        select(AssessmentItem).where(
            AssessmentItem.item_id == item_id,
            AssessmentItem.created_by_account_id == account_id,
            _author_bank_visible(),
        )
    )

    if item is None:
        raise ItemNotFoundError("Assessment item not found")

    return item


def _authorize_curriculum_read(
    access_token: str,
    account_id: UUID,
    curriculum_id: UUID,
    curriculum_revision: int,
):
    published = retrieve_published_curriculum(
        access_token,
        CurriculumIntelligenceSettings(),
        curriculum_id,
    )

    curriculum = published.curriculum

    if curriculum.curriculum_id != curriculum_id:
        raise CurriculumIntegrationError(
            503,
            "Inconsistent curriculum identity",
        )

    if curriculum.created_by_account_id != account_id:
        raise CurriculumIntegrationError(
            403,
            "Curriculum ownership required",
        )

    if (
        curriculum.status not in {"approved", "archived"}
        or curriculum.draft_revision != curriculum_revision
    ):
        raise CurriculumIntegrationError(
            409,
            "Published curriculum revision unavailable",
        )


def _resolve_scope(
    reference: AssessmentItemDraft | AssessmentItem,
    account: ActiveAccount,
    access_token: str,
):
    return resolve_authoring_context(
        access_token,
        CurriculumIntelligenceSettings(),
        account_id=account.account_id,
        curriculum_id=reference.curriculum_id,
        curriculum_revision=reference.curriculum_revision,
        objective_id=reference.objective_id,
        skill_id=reference.skill_id,
    ).scope


@router.post(
    "",
    response_model=AssessmentItemAuthorResponse,
    status_code=201,
)
def create(
    request: AssessmentItemDraft,
    session: DatabaseSession,
    account: AuthorizedAccount,
    access_token: AccessToken,
):
    """Create an instructor-provided item draft."""

    with _item_errors():
        lock_answer_access(session, account.account_id)
        scope = _resolve_scope(request, account, access_token)

        item = create_item_draft(
            session,
            request,
            scope,
            origin=ItemOrigin.INSTRUCTOR_PROVIDED,
            account_id=account.account_id,
        )
        record_answer_access(session, account.account_id, (item.item_id,))
        session.commit()

        return item


@router.get("", response_model=AssessmentItemListResponse)
def list_items(
    session: DatabaseSession,
    account: AuthorizedAccount,
    access_token: AccessToken,
    curriculum_id: UUID,
    curriculum_revision: Annotated[int, Query(ge=0)],
    objective_id: UUID | None = None,
    item_status: Annotated[ItemStatus | None, Query(alias="status")] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
):
    """List authored questions for an authorized curriculum."""

    with _item_errors():
        lock_answer_access(session, account.account_id)
        _authorize_curriculum_read(
            access_token,
            account.account_id,
            curriculum_id,
            curriculum_revision,
        )

        filters = [
            AssessmentItem.curriculum_id == curriculum_id,
            AssessmentItem.curriculum_revision == curriculum_revision,
            AssessmentItem.created_by_account_id == account.account_id,
            _author_bank_visible(),
        ]

        if objective_id is not None:
            filters.append(AssessmentItem.objective_id == objective_id)

        if item_status is not None:
            filters.append(AssessmentItem.status == item_status)

        total = session.scalar(select(func.count()).select_from(AssessmentItem).where(*filters))

        items = session.scalars(
            select(AssessmentItem)
            .where(*filters)
            .order_by(
                AssessmentItem.created_at.desc(),
                AssessmentItem.item_id,
            )
            .limit(limit)
            .offset(offset)
        ).all()

        record_answer_access(
            session,
            account.account_id,
            (item.item_id for item in items),
        )
        session.commit()

        return AssessmentItemListResponse(
            items=[AssessmentItemAuthorResponse.model_validate(item) for item in items],
            total=total or 0,
            limit=limit,
            offset=offset,
        )


@router.get(
    "/{item_id}",
    response_model=AssessmentItemAuthorResponse,
)
def retrieve(
    item_id: UUID,
    session: DatabaseSession,
    account: AuthorizedAccount,
    access_token: AccessToken,
):
    """Retrieve an instructor-owned question."""

    with _item_errors():
        lock_answer_access(session, account.account_id)
        item = _owned_item(session, item_id, account.account_id)

        _authorize_curriculum_read(
            access_token,
            account.account_id,
            item.curriculum_id,
            item.curriculum_revision,
        )

        record_answer_access(session, account.account_id, (item.item_id,))
        session.commit()
        return item


@router.put(
    "/{item_id}",
    response_model=AssessmentItemAuthorResponse,
)
def revise(
    item_id: UUID,
    request: AssessmentItemDraft,
    session: DatabaseSession,
    account: AuthorizedAccount,
    access_token: AccessToken,
):
    """Revise a draft or rejected item."""

    with _item_errors():
        lock_answer_access(session, account.account_id)
        existing = _owned_item(session, item_id, account.account_id)
        scope = _resolve_scope(existing, account, access_token)

        item = revise_item_draft(
            session,
            item_id,
            request,
            scope,
        )

        record_answer_access(session, account.account_id, (item.item_id,))
        session.commit()
        return item


@router.post(
    "/{item_id}/verify",
    response_model=AssessmentItemAuthorResponse,
)
def verify(
    item_id: UUID,
    session: DatabaseSession,
    account: AuthorizedAccount,
    access_token: AccessToken,
):
    """Independently verify a question against its approved scope."""

    with _item_errors():
        lock_answer_access(session, account.account_id)
        existing = _owned_item(session, item_id, account.account_id)
        scope = _resolve_scope(existing, account, access_token)

        item = verify_item_draft(session, item_id, scope)

        record_answer_access(session, account.account_id, (item.item_id,))
        session.commit()
        return item


@router.post(
    "/{item_id}/retire",
    response_model=AssessmentItemAuthorResponse,
)
def retire(
    item_id: UUID,
    session: DatabaseSession,
    account: AuthorizedAccount,
    access_token: AccessToken,
):
    """Retire a previously validated question."""

    with _item_errors():
        lock_answer_access(session, account.account_id)
        existing = _owned_item(session, item_id, account.account_id)
        scope = _resolve_scope(existing, account, access_token)

        item = retire_item(session, item_id, scope)

        record_answer_access(session, account.account_id, (item.item_id,))
        session.commit()
        return item
