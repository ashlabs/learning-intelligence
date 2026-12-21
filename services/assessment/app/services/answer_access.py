"""Conservative account-level answer exposure tracking."""

from collections.abc import Iterable
from datetime import UTC, datetime
from hashlib import sha256
from uuid import UUID

from sqlalchemy import and_, func, or_, select
from sqlalchemy.orm import Session

from app.models.assessment_answer_access import AssessmentAnswerAccess
from app.models.assessment_item import AssessmentItem, ItemOrigin, ItemStatus


def lock_answer_access(session: Session, account_id: UUID) -> None:
    key = int.from_bytes(
        sha256(b"assessment-answer-access:" + account_id.bytes).digest()[:8],
        byteorder="big",
        signed=True,
    )

    session.execute(select(func.pg_advisory_xact_lock(key)))


def initialize_answer_tracking(
    session: Session,
    item: AssessmentItem,
) -> None:
    if item.created_by_account_id is None:
        return

    session.add(
        AssessmentAnswerAccess(
            item_id=item.item_id,
            account_id=item.created_by_account_id,
            exposed_at=(
                datetime.now(UTC) if item.origin == ItemOrigin.INSTRUCTOR_PROVIDED else None
            ),
        )
    )

    session.flush()


def record_answer_access(
    session: Session,
    account_id: UUID,
    item_ids: Iterable[UUID],
) -> None:
    identifiers = set(item_ids)

    if not identifiers:
        return

    lock_answer_access(session, account_id)

    existing = {
        record.item_id: record
        for record in session.scalars(
            select(AssessmentAnswerAccess)
            .where(
                AssessmentAnswerAccess.account_id == account_id,
                AssessmentAnswerAccess.item_id.in_(identifiers),
            )
            .execution_options(populate_existing=True)
        ).all()
    }

    now = datetime.now(UTC)

    for item_id in identifiers:
        record = existing.get(item_id)

        if record is None:
            session.add(
                AssessmentAnswerAccess(
                    item_id=item_id,
                    account_id=account_id,
                    exposed_at=now,
                )
            )
        elif record.exposed_at is None:
            record.exposed_at = now

    session.flush()


def has_unexposed_ai_answer(
    session: Session,
    item: AssessmentItem,
    account_id: UUID,
) -> bool:
    """Establish known absence of recorded solution exposure."""

    lock_answer_access(session, account_id)

    if (
        item.origin != ItemOrigin.AI_GENERATED
        or item.created_by_account_id != account_id
        or item.skill_id is None
        or item.problem_signature is None
    ):
        return False

    record = session.get(
        AssessmentAnswerAccess,
        (item.item_id, account_id),
        populate_existing=True,
    )

    if record is None or record.exposed_at is not None:
        return False

    previously_exposed = session.scalar(
        select(AssessmentItem.item_id)
        .outerjoin(
            AssessmentAnswerAccess,
            and_(
                AssessmentAnswerAccess.item_id == AssessmentItem.item_id,
                AssessmentAnswerAccess.account_id == account_id,
            ),
        )
        .where(
            AssessmentItem.skill_id == item.skill_id,
            AssessmentItem.problem_signature == item.problem_signature,
            AssessmentItem.status.in_([ItemStatus.VALIDATED, ItemStatus.RETIRED]),
            or_(
                AssessmentAnswerAccess.exposed_at.is_not(None),
                and_(
                    AssessmentItem.created_by_account_id == account_id,
                    or_(
                        AssessmentItem.origin == ItemOrigin.INSTRUCTOR_PROVIDED,
                        AssessmentAnswerAccess.item_id.is_(None),
                    ),
                ),
            ),
        )
        .limit(1)
    )

    return previously_exposed is None
