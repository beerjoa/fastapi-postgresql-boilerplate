from collections.abc import Callable
from types import TracebackType
from typing import Self

from sqlalchemy import Column, DateTime, Integer, String, insert, select, table, update
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.todos.application.ports import TodoReadError, TodoWriteError
from app.modules.todos.domain.model import Todo, TodoTitle

# A table projection, not a mapped class and not part of any MetaData: the DDL belongs to its own Alembic revision (TODO-02).
_todos = table(
    "todos",
    Column("id", Integer),
    Column("owner_id", Integer),
    Column("title", String),
    Column("created_at", DateTime(timezone=True)),
    Column("completed_at", DateTime(timezone=True)),
)
_columns = (_todos.c.id, _todos.c.owner_id, _todos.c.title, _todos.c.created_at, _todos.c.completed_at)


def _todo(r) -> Todo:
    return Todo(id=r.id, owner_id=r.owner_id, title=TodoTitle(r.title), created_at=r.created_at, completed_at=r.completed_at)


class SqlAlchemyTodoRepository:
    """Every statement carries ``owner_id``. Nothing here reads or joins another module's tables, and nothing commits."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def add(self, todo: Todo) -> Todo:
        statement = (
            insert(_todos)
            .values({_todos.c.owner_id: todo.owner_id, _todos.c.title: todo.title.value, _todos.c.created_at: todo.created_at, _todos.c.completed_at: todo.completed_at})
            .returning(*_columns)
        )
        return _todo(await self._write(statement, one=True))

    async def list_owned(self, owner_id: int, skip: int, limit: int) -> list[Todo]:
        if skip >= 2**63:  # PostgreSQL offsets are signed bigint values.
            return []
        query = select(*_columns).where(_todos.c.owner_id == owner_id).order_by(_todos.c.id.desc()).offset(skip).limit(limit)
        return [_todo(r) for r in await self._read(query)]

    async def get_owned_for_update(self, owner_id: int, todo_id: int) -> Todo | None:
        if todo_id >= 2**31:  # The persisted ID is a signed integer.
            return None
        rows = await self._read(select(*_columns).where(_todos.c.owner_id == owner_id, _todos.c.id == todo_id).with_for_update())
        return _todo(rows[0]) if rows else None

    async def save_completion(self, todo: Todo) -> None:
        # Only the completion time is written, and only while it is still unset: the first time always wins.
        statement = (
            update(_todos).where(_todos.c.owner_id == todo.owner_id, _todos.c.id == todo.id, _todos.c.completed_at.is_(None)).values({_todos.c.completed_at: todo.completed_at}).returning(_todos.c.id)
        )
        if await self._write(statement, one=False) is None:
            raise TodoWriteError()

    # Failures of the SQLAlchemy/driver layer become safe typed errors. Anything else (a bug) propagates unchanged.
    async def _read(self, query):
        try:
            rows = (await self._session.execute(query)).all()
        except SQLAlchemyError:
            pass
        else:
            return rows
        raise TodoReadError()  # outside ``except`` so the driver error (SQL, parameters) is not chained

    async def _write(self, statement, *, one: bool):
        try:
            result = await self._session.execute(statement)
            row = result.one() if one else result.one_or_none()
        except SQLAlchemyError:
            pass
        else:
            return row
        raise TodoWriteError()


class SqlAlchemyTodoUnitOfWork:
    """Single use: opens a session on enter, closes (rolling back anything uncommitted) on exit."""

    todos: SqlAlchemyTodoRepository

    def __init__(self, session_factory: Callable[[], AsyncSession]) -> None:
        self._session_factory = session_factory
        self._session: AsyncSession | None = None

    async def __aenter__(self) -> Self:
        self._session = self._session_factory()
        self.todos = SqlAlchemyTodoRepository(self._session)
        return self

    async def __aexit__(self, exc_type: type[BaseException] | None, exc: BaseException | None, tb: TracebackType | None) -> None:
        session, self._session = self._session, None
        if session is not None:
            await session.close()

    async def commit(self) -> None:
        assert self._session is not None
        try:
            await self._session.commit()
        except SQLAlchemyError:
            pass
        else:
            return
        raise TodoWriteError()  # outside ``except`` so no driver text is chained; the session is closed (rolled back) on exit
