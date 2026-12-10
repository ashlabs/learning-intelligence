"""Account initialization and retrieval operations."""

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.core.security import AuthenticatedIdentity
from app.models.account import Account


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
