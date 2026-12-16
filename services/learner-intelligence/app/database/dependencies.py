"""Request-scoped database session dependencies."""

from collections.abc import Iterator

from fastapi import Request
from sqlalchemy.orm import Session


def get_database_session(request: Request) -> Iterator[Session]:
    """Provide an independent database session for each request."""
    session_factory = request.app.state.session_factory

    with session_factory() as session:
        yield session
