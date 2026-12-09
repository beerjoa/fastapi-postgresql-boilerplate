from types import TracebackType
from typing import Protocol, Self

from app.modules.accounts.application.dto import TokenClaims
from app.modules.accounts.domain.model import Account, Credential


class AccountReadError(Exception):
    """A database read failed. Carries no driver text, SQL or parameters; Presentation maps it to the HTTP error later."""

    code = "database_error"
    reason = "Database error"

    def __init__(self) -> None:
        super().__init__(self.reason)


class InvalidCredentials(Exception):
    """The token is not acceptable. Fixed reason: never carries token text, claims or library errors."""

    reason = "Invalid credentials"

    def __init__(self) -> None:
        super().__init__(self.reason)


class ActiveAccountNotFound(Exception):
    """The token was readable but no active account matches it. Distinct from ``InvalidCredentials``."""

    reason = "No active account matched"

    def __init__(self) -> None:
        super().__init__(self.reason)


class InvalidPassword(Exception):
    pass


class PasswordHasher(Protocol):
    def verify(self, plain: str, credential: Credential) -> bool: ...


class TokenService(Protocol):
    def issue(self, *, account_id: int, username: str, email: str) -> str: ...

    def decode_legacy(self, token: str) -> TokenClaims:
        """The legacy reader's rules (optional ``exp``, ``sub`` ignored, lenient coercion). Raises ``InvalidCredentials``."""
        ...

    def decode_strict(self, token: str) -> TokenClaims:
        """Signature, required unexpired integer ``exp``, access purpose and exactly typed claims. Raises ``InvalidCredentials``."""
        ...


class AccountRepository(Protocol):
    async def list_page(self, skip: int, limit: int) -> list[Account]:
        """OFFSET/LIMIT page with no filter and no ordering. Raises ``AccountReadError`` on a SQLAlchemy ``DatabaseError``."""
        ...

    async def find_sign_in_account(self, email: str) -> tuple[Account, Credential] | None: ...

    async def find_active_by_email(self, email: str) -> Account | None:
        """First active row with this exact e-mail (no ordering, as legacy). Raises ``AccountReadError`` on a ``DatabaseError``."""
        ...

    async def get_by_id(self, account_id: int) -> Account | None:
        """v1 target lookup, including deleted rows."""
        ...

    async def find_active_by_id(self, account_id: int) -> Account | None:
        """The active row with this id, or ``None``. Raises ``AccountReadError`` on a ``DatabaseError``."""
        ...


class AccountUnitOfWork(Protocol):
    """One short-lived session per use case call; ``__aexit__`` always releases it."""

    accounts: AccountRepository

    async def __aenter__(self) -> Self: ...

    async def __aexit__(self, exc_type: type[BaseException] | None, exc: BaseException | None, tb: TracebackType | None) -> None: ...

    async def commit(self) -> None: ...
