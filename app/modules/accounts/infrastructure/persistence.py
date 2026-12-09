from collections.abc import Callable
from types import TracebackType
from typing import Self

from sqlalchemy import column, select, table
from sqlalchemy.exc import DatabaseError
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.accounts.application.ports import AccountReadError
from app.modules.accounts.domain.model import Account, AccountId

# Lightweight Core projection of the public ``users`` columns. Credential columns are not
# declared, so they cannot be selected; untyped columns keep the driver values the legacy ORM returns.
_users = table(
    "users",
    column("id"),
    column("username"),
    column("email"),
    column("created_at"),
    column("updated_at"),
    column("deleted_at"),
)


class SqlAlchemyAccountRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def list_page(self, skip: int, limit: int) -> list[Account]:
        query = select(*_users.c).offset(skip).limit(limit)  # same shape as legacy: no ORDER BY, no filter
        failed = False
        try:
            rows = (await self._session.execute(query)).all()
        except DatabaseError:  # narrow like legacy: other driver errors (e.g. negative OFFSET/LIMIT) propagate unchanged
            failed = True
        if failed:  # raised outside ``except`` so the driver error (SQL, parameters) is not chained
            raise AccountReadError()
        return [
            Account(
                id=None if r.id is None else AccountId(r.id),
                username=r.username,
                email=r.email,
                created_at=r.created_at,
                updated_at=r.updated_at,
                deleted_at=r.deleted_at,
            )
            for r in rows
        ]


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
        await self._session.commit()
