from dataclasses import dataclass, field
from datetime import datetime


@dataclass(frozen=True, slots=True)
class ListAccounts:
    """Paging as the legacy ``GET /users`` passes it: not validated here, so the database decides."""

    skip: int = 0
    limit: int = 100


@dataclass(frozen=True, slots=True)
class TokenClaims:
    """The identity a token asserts; resolved against storage by the use case, never trusted on its own."""

    account_id: int
    email: str


@dataclass(frozen=True, slots=True)
class AccountView:
    """Public account fields only (legacy ``UserBase``); never credentials."""

    id: int | None
    username: str
    email: str
    created_at: datetime | None
    updated_at: datetime | None
    deleted_at: datetime | None


@dataclass(frozen=True, slots=True)
class SignIn:
    email: str
    password: str = field(repr=False)


@dataclass(frozen=True, slots=True)
class SignUp:
    username: str
    email: str
    password: str = field(repr=False)


@dataclass(frozen=True, slots=True)
class AuthResult:
    account: AccountView
    access_token: str = field(repr=False)
