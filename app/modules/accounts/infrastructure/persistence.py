from collections.abc import Callable
from types import TracebackType
from typing import Self

from sqlalchemy import column, func, insert, or_, select, table, update
from sqlalchemy.exc import DatabaseError
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.accounts.application.dto import UNSET, Unset
from app.modules.accounts.application.ports import AccountReadError, AccountWriteError
from app.modules.accounts.domain.model import Account, AccountId, Credential

_public_columns = (
    column("id"),
    column("username"),
    column("email"),
    column("created_at"),
    column("updated_at"),
    column("deleted_at"),
)
_users = table("users", *_public_columns, column("salt"), column("hashed_password"))


def _account(r) -> Account:
    return Account(
        id=None if r.id is None else AccountId(r.id),
        username=r.username,
        email=r.email,
        created_at=r.created_at,
        updated_at=r.updated_at,
        deleted_at=r.deleted_at,
    )


class SqlAlchemyAccountRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def list_page(self, skip: int, limit: int) -> list[Account]:
        query = select(*_public_columns).offset(skip).limit(limit)  # same shape as legacy: no ORDER BY, no filter
        return [_account(r) for r in await self._all(query)]

    async def find_sign_in_account(self, email: str) -> tuple[Account, Credential] | None:
        query = select(*_public_columns, _users.c.salt, _users.c.hashed_password).where(_users.c.email == email, _users.c.deleted_at.is_(None))
        rows = await self._all(query)
        if not rows:
            return None
        row = rows[0]
        return _account(row), Credential(salt=row.salt, digest=row.hashed_password)

    async def find_active_by_email(self, email: str) -> Account | None:
        # Legacy shape: first matching row, no ORDER BY and no LIMIT.
        rows = await self._all(select(*_public_columns).where(_users.c.email == email, _users.c.deleted_at.is_(None)))
        return _account(rows[0]) if rows else None

    async def get_by_id(self, account_id: int) -> Account | None:
        rows = await self._all(select(*_public_columns).where(_users.c.id == account_id).limit(1))
        return _account(rows[0]) if rows else None

    async def find_active_by_id(self, account_id: int) -> Account | None:
        rows = await self._all(select(*_public_columns).where(_users.c.id == account_id, _users.c.deleted_at.is_(None)))
        return _account(rows[0]) if rows else None

    async def has_active_duplicate(self, username: str, email: str) -> bool:
        # Legacy shape: either value matches an active row. No normalization and no uniqueness policy of its own.
        query = select(_users.c.id).where(or_(_users.c.username == username, _users.c.email == email), _users.c.deleted_at.is_(None)).limit(1)
        return bool(await self._all(query))

    async def lock_active_by_id(self, account_id: int) -> Account | None:
        # Under READ COMMITTED a waiting FOR UPDATE rechecks ``deleted_at`` against the row the other transaction committed.
        rows = await self._all(select(*_public_columns).where(_users.c.id == account_id, _users.c.deleted_at.is_(None)).with_for_update())
        return _account(rows[0]) if rows else None

    async def update(self, account_id: int, *, username: str | None | Unset, email: str | None | Unset, credential: Credential | None) -> Account:
        # Only the given columns are written; updated_at is left to the DB trigger.
        values: dict = {}
        if username is not UNSET:
            values[_users.c.username] = username
        if email is not UNSET:
            values[_users.c.email] = email
        if credential is not None:
            values[_users.c.salt] = credential.salt
            values[_users.c.hashed_password] = credential.digest
        statement = update(_users).where(_users.c.id == account_id, _users.c.deleted_at.is_(None)).values(values).returning(*_public_columns)
        try:
            row = (await self._session.execute(statement)).one()
        except DatabaseError:  # narrow like the reads: other driver errors propagate unchanged
            pass
        else:
            return _account(row)
        raise AccountWriteError()  # outside ``except`` so the driver error (SQL, parameters) is not chained

    async def add(self, username: str, email: str, credential: Credential) -> Account:
        # updated_at and deleted_at are sent as explicit NULLs like the legacy INSERT, so the column default does not fill updated_at.
        statement = (
            insert(_users)
            .values(
                {
                    _users.c.username: username,
                    _users.c.email: email,
                    _users.c.salt: credential.salt,
                    _users.c.hashed_password: credential.digest,
                    _users.c.updated_at: None,
                    _users.c.deleted_at: None,
                }
            )
            .returning(*_public_columns)
        )
        try:
            row = (await self._session.execute(statement)).one()
        except DatabaseError:  # narrow like the reads: other driver errors propagate unchanged
            pass
        else:
            return _account(row)
        raise AccountWriteError()  # outside ``except`` so the driver error (SQL, parameters) is not chained

    async def deactivate(self, account_id: int) -> Account:
        statement = update(_users).where(_users.c.id == account_id, _users.c.deleted_at.is_(None)).values({_users.c.deleted_at: func.now()}).returning(*_public_columns)
        try:
            row = (await self._session.execute(statement)).one()
        except DatabaseError:
            pass
        else:
            return _account(row)
        raise AccountWriteError()

    async def _all(self, query):
        try:
            rows = (await self._session.execute(query)).all()
        except DatabaseError:  # narrow like legacy: other driver errors (e.g. negative OFFSET/LIMIT) propagate unchanged
            pass
        else:
            return rows
        raise AccountReadError()  # outside ``except`` so the driver error (SQL, parameters) is not chained


class SqlAlchemyAccountUnitOfWork:
    """Single use: opens a session on enter, closes (rolling back anything uncommitted) on exit."""

    accounts: SqlAlchemyAccountRepository

    def __init__(self, session_factory: Callable[[], AsyncSession]) -> None:
        self._session_factory = session_factory
        self._session: AsyncSession | None = None

    async def __aenter__(self) -> Self:
        self._session = self._session_factory()
        self.accounts = SqlAlchemyAccountRepository(self._session)
        return self

    async def __aexit__(self, exc_type: type[BaseException] | None, exc: BaseException | None, tb: TracebackType | None) -> None:
        session, self._session = self._session, None
        if session is not None:
            await session.close()

    async def commit(self) -> None:
        assert self._session is not None
        try:
            await self._session.commit()
        except DatabaseError:
            pass
        else:
            return
        raise AccountWriteError()  # outside ``except`` so no driver text is chained; the session is closed (rolled back) on exit
