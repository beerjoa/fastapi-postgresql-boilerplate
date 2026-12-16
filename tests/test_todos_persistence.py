"""TODO-01: SQL adapter for ``todos`` without a database.

Statements are compiled for PostgreSQL and a fake session scripts the results. This pins query shape, owner scoping, error mapping and the
unit-of-work lifecycle. It does not prove real locking or rollback: those need the Alembic-built database of TODO-03.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest
from sqlalchemy.dialects import postgresql
from sqlalchemy.dialects.postgresql.asyncpg import PGDialect_asyncpg
from sqlalchemy.exc import DatabaseError, InterfaceError, OperationalError
from sqlalchemy.exc import TimeoutError as PoolTimeoutError

from app.modules.todos.application.ports import TodoReadError, TodoWriteError
from app.modules.todos.domain.model import Todo, TodoTitle
from app.modules.todos.infrastructure.persistence import SqlAlchemyTodoRepository, SqlAlchemyTodoUnitOfWork

T0 = datetime(2024, 1, 2, 3, 4, 5, tzinfo=UTC)
T1 = T0 + timedelta(hours=1)


def _row(n: int = 1, owner_id: int = 7, title: str = "t", completed_at: datetime | None = None) -> SimpleNamespace:
    return SimpleNamespace(id=n, owner_id=owner_id, title=title, created_at=T0, completed_at=completed_at)


class FakeResult:
    def __init__(self, rows: list) -> None:
        self._rows = rows

    def all(self) -> list:
        return self._rows

    def one(self):
        assert len(self._rows) == 1
        return self._rows[0]

    def one_or_none(self):
        return self._rows[0] if self._rows else None


class FakeSession:
    def __init__(self, rows: list | None = None, error: Exception | None = None, commit_error: Exception | None = None) -> None:
        self.rows = rows or []
        self.error = error
        self.commit_error = commit_error
        self.statements: list = []
        self.commits = 0
        self.closed = 0

    async def execute(self, statement):
        self.statements.append(statement)
        if self.error is not None:
            raise self.error
        return FakeResult(self.rows)

    async def commit(self) -> None:
        if self.commit_error is not None:
            raise self.commit_error
        self.commits += 1

    async def close(self) -> None:
        self.closed += 1

    def sql(self, index: int = 0) -> str:
        compiled = self.statements[index].compile(dialect=postgresql.dialect())
        return " ".join(str(compiled).split())

    def params(self, index: int = 0) -> dict:
        return dict(self.statements[index].compile(dialect=postgresql.dialect()).params)


def _db_error() -> DatabaseError:
    return DatabaseError("SELECT secret FROM todos WHERE title = :t", {"t": "private title"}, Exception("password authentication failed"))


# --------------------------------------------------------------------------- query shape and owner scope


@pytest.mark.asyncio
async def test_list_owned_filters_by_owner_orders_newest_first_and_pages() -> None:
    session = FakeSession([_row(3), _row(2)])

    todos = await SqlAlchemyTodoRepository(session).list_owned(7, 5, 10)  # type: ignore[arg-type]

    assert [t.id for t in todos] == [3, 2]
    sql, params = session.sql(), session.params()
    assert "WHERE todos.owner_id = %(owner_id_1)s" in sql and params["owner_id_1"] == 7
    assert "ORDER BY todos.id DESC" in sql and "LIMIT %(param_1)s OFFSET %(param_2)s" in sql
    assert (params["param_1"], params["param_2"]) == (10, 5)
    assert "FOR UPDATE" not in sql


@pytest.mark.asyncio
async def test_large_offsets_use_bigint_or_return_an_empty_page() -> None:
    session = FakeSession([])
    repository = SqlAlchemyTodoRepository(session)  # type: ignore[arg-type]
    assert await repository.list_owned(7, 2**31, 10) == []
    assert "OFFSET $3::BIGINT" in str(session.statements[0].compile(dialect=PGDialect_asyncpg()))
    assert await repository.list_owned(7, 2**63, 10) == []
    assert len(session.statements) == 1


@pytest.mark.asyncio
async def test_id_beyond_integer_column_range_cannot_match() -> None:
    session = FakeSession([])
    assert await SqlAlchemyTodoRepository(session).get_owned_for_update(7, 2**31) is None  # type: ignore[arg-type]
    assert not session.statements


@pytest.mark.asyncio
async def test_get_owned_for_update_locks_by_owner_and_id() -> None:
    session = FakeSession([_row(4, owner_id=7)])

    todo = await SqlAlchemyTodoRepository(session).get_owned_for_update(7, 4)  # type: ignore[arg-type]

    assert todo is not None and (todo.id, todo.owner_id) == (4, 7)
    sql, params = session.sql(), session.params()
    assert "WHERE todos.owner_id = %(owner_id_1)s AND todos.id = %(id_1)s" in sql and sql.endswith("FOR UPDATE")
    assert (params["owner_id_1"], params["id_1"]) == (7, 4)


@pytest.mark.asyncio
async def test_get_owned_for_update_without_a_row_is_none() -> None:
    assert await SqlAlchemyTodoRepository(FakeSession([])).get_owned_for_update(7, 4) is None  # type: ignore[arg-type]


@pytest.mark.asyncio
async def test_add_inserts_the_entity_values_and_returns_the_stored_row() -> None:
    session = FakeSession([_row(9, owner_id=7, title="buy milk")])
    todo = Todo(id=None, owner_id=7, title=TodoTitle("buy milk"), created_at=T0)

    saved = await SqlAlchemyTodoRepository(session).add(todo)  # type: ignore[arg-type]

    assert saved == Todo(id=9, owner_id=7, title=TodoTitle("buy milk"), created_at=T0, completed_at=None)
    sql, params = session.sql(), session.params()
    assert sql.startswith("INSERT INTO todos (owner_id, title, created_at, completed_at)") and "RETURNING todos.id, todos.owner_id" in sql
    assert (params["owner_id"], params["title"], params["created_at"], params["completed_at"]) == (7, "buy milk", T0, None)


@pytest.mark.asyncio
async def test_save_completion_writes_only_the_completion_time_of_the_owned_open_row() -> None:
    session = FakeSession([SimpleNamespace(id=4)])
    todo = Todo(id=4, owner_id=7, title=TodoTitle("t"), created_at=T0, completed_at=T1)

    await SqlAlchemyTodoRepository(session).save_completion(todo)  # type: ignore[arg-type]

    sql, params = session.sql(), session.params()
    assert sql.startswith("UPDATE todos SET completed_at=%(completed_at)s")
    assert "WHERE todos.owner_id = %(owner_id_1)s AND todos.id = %(id_1)s AND todos.completed_at IS NULL" in sql
    assert (params["completed_at"], params["owner_id_1"], params["id_1"]) == (T1, 7, 4)
    assert "title" not in sql.split(" WHERE ")[0] and "owner_id=" not in sql.split(" WHERE ")[0]  # owner and title are never rewritten


@pytest.mark.asyncio
async def test_save_completion_that_matches_no_row_is_a_write_error() -> None:
    todo = Todo(id=4, owner_id=7, title=TodoTitle("t"), created_at=T0, completed_at=T1)

    with pytest.raises(TodoWriteError):
        await SqlAlchemyTodoRepository(FakeSession([])).save_completion(todo)  # type: ignore[arg-type]


@pytest.mark.asyncio
async def test_no_statement_touches_accounts_data() -> None:
    session = FakeSession([_row(1)])
    repository = SqlAlchemyTodoRepository(session)  # type: ignore[arg-type]
    await repository.list_owned(7, 0, 50)
    await repository.get_owned_for_update(7, 1)
    await repository.add(Todo(id=None, owner_id=7, title=TodoTitle("t"), created_at=T0))
    session.rows = [SimpleNamespace(id=1)]
    await repository.save_completion(Todo(id=1, owner_id=7, title=TodoTitle("t"), created_at=T0, completed_at=T1))

    for index in range(len(session.statements)):
        sql = session.sql(index).lower()
        assert " join " not in sql and "users" not in sql and "todos" in sql


# --------------------------------------------------------------------------- error mapping


@pytest.mark.asyncio
@pytest.mark.parametrize("error", [_db_error(), OperationalError("s", {}, Exception("x")), InterfaceError("s", {}, Exception("x")), PoolTimeoutError("pool")], ids=type)
async def test_database_failures_are_typed_without_driver_text_or_chaining(error: Exception) -> None:
    repository = SqlAlchemyTodoRepository(FakeSession(error=error))  # type: ignore[arg-type]
    todo = Todo(id=1, owner_id=7, title=TodoTitle("t"), created_at=T0, completed_at=T1)

    for call, expected in (
        (repository.list_owned(7, 0, 1), TodoReadError),
        (repository.get_owned_for_update(7, 1), TodoReadError),
        (repository.add(todo), TodoWriteError),
        (repository.save_completion(todo), TodoWriteError),
    ):
        with pytest.raises(expected) as raised:
            await call
        assert str(raised.value) == "Database error" and raised.value.code == "database_error"
        assert raised.value.__cause__ is None and raised.value.__context__ is None


@pytest.mark.asyncio
async def test_non_database_errors_propagate_unchanged() -> None:
    boom = RuntimeError("bug")
    repository = SqlAlchemyTodoRepository(FakeSession(error=boom))  # type: ignore[arg-type]

    with pytest.raises(RuntimeError) as raised:
        await repository.list_owned(7, 0, 1)
    assert raised.value is boom


# --------------------------------------------------------------------------- unit of work


@pytest.mark.asyncio
async def test_unit_of_work_opens_a_session_per_enter_and_closes_it_on_exit_without_committing() -> None:
    sessions: list[FakeSession] = []

    def factory() -> FakeSession:
        sessions.append(FakeSession())
        return sessions[-1]

    for _ in range(2):
        uow = SqlAlchemyTodoUnitOfWork(factory)  # type: ignore[arg-type]
        async with uow:
            assert isinstance(uow.todos, SqlAlchemyTodoRepository)

    assert len(sessions) == 2 and sessions[0] is not sessions[1]
    assert [(s.commits, s.closed) for s in sessions] == [(0, 1), (0, 1)]


@pytest.mark.asyncio
async def test_unit_of_work_commit_is_explicit_and_exit_still_closes_on_error() -> None:
    session = FakeSession()
    uow = SqlAlchemyTodoUnitOfWork(lambda: session)  # type: ignore[arg-type]

    with pytest.raises(ValueError):
        async with uow:
            await uow.commit()
            raise ValueError("later failure")

    assert (session.commits, session.closed) == (1, 1)


@pytest.mark.asyncio
async def test_commit_failure_is_a_typed_write_error_and_the_session_is_still_released() -> None:
    session = FakeSession(commit_error=_db_error())
    uow = SqlAlchemyTodoUnitOfWork(lambda: session)  # type: ignore[arg-type]

    with pytest.raises(TodoWriteError) as raised:
        async with uow:
            await uow.commit()

    assert str(raised.value) == "Database error" and raised.value.__cause__ is None
    assert session.closed == 1
