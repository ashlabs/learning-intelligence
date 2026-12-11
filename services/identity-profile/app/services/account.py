"""Account initialization and retrieval operations."""

from sqlalchemy import select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.core.security import AuthenticatedIdentity
from app.models.account import Account, AccountStatus
from app.models.learner_access import LearnerAccess, LearnerAccessStatus
from app.schemas.events import EventType
from app.services.outbox import record_event


def get_account(
    session: Session,
    identity: AuthenticatedIdentity,
) -> Account | None:
    """Retrieve an account associated with an authenticated identity."""
    statement = select(Account).where(
        Account.identity_provider_issuer == identity.issuer,
        Account.identity_provider_subject == identity.subject,
    )

    return session.scalar(statement)


def initialize_account(
    session: Session,
    identity: AuthenticatedIdentity,
) -> Account:
    """Initialize an account without creating duplicate identities."""
    statement = (
        insert(Account)
        .values(
            identity_provider_issuer=identity.issuer,
            identity_provider_subject=identity.subject,
        )
        .on_conflict_do_nothing(
            constraint="uq_accounts_external_identity",
        )
    )

    try:
        session.execute(statement)

        account = get_account(session, identity)

        if account is None:
            raise RuntimeError("Account initialization failed")

        session.commit()
        return account

    except Exception:
        session.rollback()
        raise


def deactivate_account(
    session: Session,
    account: Account,
) -> None:
    """Deactivate an account and revoke its learner access."""
    try:
        stored_account = session.scalar(
            select(Account).where(Account.account_id == account.account_id).with_for_update()
        )

        if stored_account is None:
            raise LookupError("Account not found")

        if stored_account.status == AccountStatus.DEACTIVATED:
            return

        stored_account.status = AccountStatus.DEACTIVATED

        revoked_relationships = session.execute(
            update(LearnerAccess)
            .where(
                LearnerAccess.account_id == account.account_id,
                LearnerAccess.status == LearnerAccessStatus.ACTIVE,
            )
            .values(status=LearnerAccessStatus.REVOKED)
            .returning(
                LearnerAccess.learner_access_id,
                LearnerAccess.learner_id,
                LearnerAccess.account_id,
            )
        ).all()

        for relationship in revoked_relationships:
            record_event(
                session,
                EventType.LEARNER_ACCESS_REVOKED,
                {
                    "learner_access_id": relationship.learner_access_id,
                    "learner_id": relationship.learner_id,
                    "account_id": relationship.account_id,
                },
            )

        session.commit()

    except Exception:
        session.rollback()
        raise
