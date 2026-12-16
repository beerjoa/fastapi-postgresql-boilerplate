from dataclasses import dataclass
from datetime import datetime
from typing import NewType

AccountId = NewType("AccountId", int)  # value of users.id


@dataclass(frozen=True, slots=True)
class Account:
    """A row of ``users`` as the accounts module sees it.

    Credentials (salt/hash) are intentionally absent: the list read never loads them.
    A ``Credential`` value object arrives with the use cases that need it.
    """

    id: AccountId | None
    username: str
    email: str
    created_at: datetime | None
    updated_at: datetime | None
    deleted_at: datetime | None

    @property
    def is_active(self) -> bool:
        return self.deleted_at is None


@dataclass(frozen=True, slots=True, repr=False)
class Credential:
    salt: str
    digest: str | None
