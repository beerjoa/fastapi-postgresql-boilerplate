from types import TracebackType
from typing import Protocol, Self

from app.modules.accounts.domain.model import Account


class AccountReadError(Exception):
    """A database read failed. Carries no driver text, SQL or parameters; Presentation maps it to the HTTP error later."""

    code = "database_error"
    reason = "Database error"

    def __init__(self) -> None:
        super().__init__(self.reason)


class AccountRepository(Protocol):
    async def list_page(self, skip: int, limit: int) -> list[Account]:
        """OFFSET/LIMIT page with no filter and no ordering. Raises ``AccountReadError`` on a SQLAlchemy ``DatabaseError``."""
        ...


class AccountUnitOfWork(Protocol):
    """One short-lived session per use case call; ``__aexit__`` always releases it."""

    accounts: AccountRepository

    async def __aenter__(self) -> Self: ...

    async def __aexit__(self, exc_type: type[BaseException] | None, exc: BaseException | None, tb: TracebackType | None) -> None: ...

    async def commit(self) -> None: ...
