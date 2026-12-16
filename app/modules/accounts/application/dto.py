from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum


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


class Unset(Enum):
    """Marks a PATCH field the client did not send. An explicit ``None`` is a different request."""

    UNSET = "UNSET"


UNSET = Unset.UNSET


@dataclass(frozen=True, slots=True)
class UpdateAccount:
    """Legacy ``PATCH /users`` input. ``username``/``email``: ``UNSET`` leaves the column alone, ``None`` is written as NULL.

    ``password``: ``UNSET``, ``None`` and empty all mean no change, as in legacy; only the use case collapses them.
    """

    username: str | None | Unset = UNSET
    email: str | None | Unset = UNSET
    password: str | None | Unset = field(default=UNSET, repr=False)


@dataclass(frozen=True, slots=True)
class AuthResult:
    account: AccountView
    access_token: str = field(repr=False)
