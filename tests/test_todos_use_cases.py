"""TODO-01: ``TodoUseCases`` against fake ports. A fake port succeeding proves no real DB rollback or lock behavior."""

from __future__ import annotations

from dataclasses import FrozenInstanceError, fields
from datetime import UTC, datetime, timedelta

import pytest

from app.modules.todos.application.dto import CreateTodo, ListTodos, TodoView
from app.modules.todos.application.ports import InvalidTitle, TodoNotFound, TodoReadError, TodoWriteError
from app.modules.todos.application.use_cases import TodoUseCases
from app.modules.todos.domain.model import Todo, TodoTitle

T0 = datetime(2024, 1, 2, 3, 4, 5, tzinfo=UTC)
T1 = T0 + timedelta(hours=1)
T2 = T0 + timedelta(hours=2)


class FakeRepository:
    def __init__(self, rows: list[Todo] | None = None, fail: Exception | None = None) -> None:
        self.rows = list(rows or [])
        self.fail = fail
        self.calls: list[tuple] = []

    def _maybe_fail(self) -> None:
        if self.fail is not None:
            raise self.fail

    async def add(self, todo: Todo) -> Todo:
        self.calls.append(("add", todo))
        self._maybe_fail()
        saved = Todo(id=len(self.rows) + 100, owner_id=todo.owner_id, title=todo.title, created_at=todo.created_at, completed_at=todo.completed_at)
        self.rows.append(saved)
        return saved

    async def list_owned(self, owner_id: int, skip: int, limit: int) -> list[Todo]:
        self.calls.append(("list_owned", owner_id, skip, limit))
        self._maybe_fail()
        mine = sorted((t for t in self.rows if t.owner_id == owner_id), key=lambda t: t.id or 0, reverse=True)
        return mine[skip : skip + limit]

    async def get_owned_for_update(self, owner_id: int, todo_id: int) -> Todo | None:
        self.calls.append(("get_owned_for_update", owner_id, todo_id))
        self._maybe_fail()
        return next((t for t in self.rows if t.owner_id == owner_id and t.id == todo_id), None)

    async def save_completion(self, todo: Todo) -> None:
        self.calls.append(("save_completion", todo.owner_id, todo.id, todo.completed_at))
        self._maybe_fail()


class FakeUnitOfWork:
    def __init__(self, repository: FakeRepository, commit_error: Exception | None = None) -> None:
        self.todos = repository
        self.commit_error = commit_error
        self.entered = 0
        self.exited: list[type[BaseException] | None] = []
        self.commits = 0

    async def __aenter__(self) -> FakeUnitOfWork:
        self.entered += 1
        return self

    async def __aexit__(self, exc_type, exc, tb) -> None:
        self.exited.append(exc_type)

    async def commit(self) -> None:
        if self.commit_error is not None:
            raise self.commit_error
        self.commits += 1


def _todo(n: int, owner_id: int = 7, completed_at: datetime | None = None) -> Todo:
    return Todo(id=n, owner_id=owner_id, title=TodoTitle(f"todo {n}"), created_at=T0, completed_at=completed_at)


def _fixture(rows: list[Todo] | None = None, *, fail: Exception | None = None, commit_error: Exception | None = None, clock_values: list[datetime] | None = None):
    repository = FakeRepository(rows, fail)
    made: list[FakeUnitOfWork] = []
    times = iter(clock_values or [T1, T2])

    def factory() -> FakeUnitOfWork:
        made.append(FakeUnitOfWork(repository, commit_error))
        return made[-1]

    return TodoUseCases(factory, lambda: next(times)), repository, made


def test_view_projects_public_fields_only() -> None:
    assert {f.name for f in fields(TodoView)} == {"id", "title", "created_at", "completed_at"}  # no owner_id
    view = TodoView(id=1, title="t", created_at=T0, completed_at=None)
    with pytest.raises(FrozenInstanceError):
        view.title = "x"  # type: ignore[misc]


def test_list_defaults_match_the_http_contract() -> None:
    assert ListTodos() == ListTodos(skip=0, limit=50)


# --------------------------------------------------------------------------- create


@pytest.mark.asyncio
async def test_create_commits_once_with_the_given_owner_the_clock_time_and_a_trimmed_title() -> None:
    use_cases, repository, made = _fixture(clock_values=[T1])

    view = await use_cases.create(7, CreateTodo(title="  buy milk  "))

    assert view == TodoView(id=100, title="buy milk", created_at=T1, completed_at=None)
    (call,) = repository.calls
    assert call[0] == "add" and call[1].owner_id == 7 and call[1].id is None and call[1].created_at == T1 and call[1].completed_at is None
    assert len(made) == 1 and made[0].commits == 1 and made[0].exited == [None]


@pytest.mark.asyncio
@pytest.mark.parametrize("title", ["", "   ", "x" * 121, "invalid\x00title"])
async def test_create_with_an_invalid_title_never_opens_storage(title: str) -> None:
    use_cases, repository, made = _fixture()

    with pytest.raises(InvalidTitle) as raised:
        await use_cases.create(7, CreateTodo(title=title))

    assert made == [] and repository.calls == []
    assert raised.value.__cause__ is None and raised.value.__suppress_context__  # the input is not chained to the error


@pytest.mark.asyncio
async def test_create_write_failure_returns_nothing_and_does_not_commit() -> None:
    use_cases, _, made = _fixture(fail=TodoWriteError())

    with pytest.raises(TodoWriteError):
        await use_cases.create(7, CreateTodo(title="t"))

    assert made[0].commits == 0 and made[0].exited == [TodoWriteError]


@pytest.mark.asyncio
async def test_create_commit_failure_propagates() -> None:
    use_cases, _, made = _fixture(commit_error=TodoWriteError())

    with pytest.raises(TodoWriteError):
        await use_cases.create(7, CreateTodo(title="t"))

    assert made[0].commits == 0 and made[0].exited == [TodoWriteError]


# --------------------------------------------------------------------------- list


@pytest.mark.asyncio
async def test_list_passes_the_owner_and_paging_and_never_commits() -> None:
    use_cases, repository, made = _fixture([_todo(1), _todo(2), _todo(3, owner_id=8)])

    views = await use_cases.list_owned(7, ListTodos(skip=0, limit=50))

    assert [v.id for v in views] == [2, 1]  # newest first, other owner's row absent
    assert repository.calls == [("list_owned", 7, 0, 50)]
    assert made[0].commits == 0 and made[0].exited == [None]


@pytest.mark.asyncio
async def test_list_for_an_owner_without_rows_is_empty() -> None:
    use_cases, _, _ = _fixture([_todo(1, owner_id=8)])
    assert await use_cases.list_owned(7, ListTodos()) == []


@pytest.mark.asyncio
async def test_list_read_failure_propagates_typed_and_releases_the_unit_of_work() -> None:
    use_cases, _, made = _fixture(fail=TodoReadError())

    with pytest.raises(TodoReadError):
        await use_cases.list_owned(7, ListTodos())

    assert made[0].commits == 0 and made[0].exited == [TodoReadError]


# --------------------------------------------------------------------------- complete


@pytest.mark.asyncio
async def test_complete_locks_the_owned_row_writes_the_clock_time_and_commits_once() -> None:
    use_cases, repository, made = _fixture([_todo(1)], clock_values=[T1])

    view = await use_cases.complete(7, 1)

    assert view == TodoView(id=1, title="todo 1", created_at=T0, completed_at=T1)
    assert repository.calls == [("get_owned_for_update", 7, 1), ("save_completion", 7, 1, T1)]
    assert made[0].commits == 1


@pytest.mark.asyncio
async def test_repeated_completion_keeps_the_first_time_without_writing_or_committing() -> None:
    use_cases, repository, made = _fixture([_todo(1)], clock_values=[T1, T2])

    first = await use_cases.complete(7, 1)
    again = await use_cases.complete(7, 1)

    assert first.completed_at == T1 and again.completed_at == T1
    assert [c[0] for c in repository.calls] == ["get_owned_for_update", "save_completion", "get_owned_for_update"]
    assert [u.commits for u in made] == [1, 0]
    assert made[1].exited == [None]


@pytest.mark.asyncio
async def test_completing_a_row_completed_elsewhere_returns_its_stored_time_untouched() -> None:
    use_cases, repository, made = _fixture([_todo(1, completed_at=T0)])

    view = await use_cases.complete(7, 1)

    assert view.completed_at == T0
    assert [c[0] for c in repository.calls] == ["get_owned_for_update"] and made[0].commits == 0


@pytest.mark.asyncio
@pytest.mark.parametrize("caller,todo_id", [(7, 99), (8, 1)], ids=["missing", "owned-by-someone-else"])
async def test_missing_and_foreign_rows_are_the_same_not_found_without_a_commit(caller: int, todo_id: int) -> None:
    use_cases, repository, made = _fixture([_todo(1, owner_id=7)])

    with pytest.raises(TodoNotFound) as raised:
        await use_cases.complete(caller, todo_id)

    assert str(raised.value) == "Todo not found"
    assert repository.calls == [("get_owned_for_update", caller, todo_id)]
    assert made[0].commits == 0 and made[0].exited == [TodoNotFound]


@pytest.mark.asyncio
async def test_complete_never_writes_another_owners_row() -> None:
    foreign = _todo(1, owner_id=8)
    use_cases, _, _ = _fixture([foreign])

    with pytest.raises(TodoNotFound):
        await use_cases.complete(7, 1)

    assert foreign.completed_at is None


@pytest.mark.asyncio
async def test_complete_write_failure_returns_nothing_and_does_not_commit() -> None:
    class FailingSave(FakeRepository):
        async def save_completion(self, todo: Todo) -> None:
            raise TodoWriteError()

    repository = FailingSave([_todo(1)])
    made: list[FakeUnitOfWork] = []

    def factory() -> FakeUnitOfWork:
        made.append(FakeUnitOfWork(repository))
        return made[-1]

    with pytest.raises(TodoWriteError):
        await TodoUseCases(factory, lambda: T1).complete(7, 1)

    assert made[0].commits == 0 and made[0].exited == [TodoWriteError]


@pytest.mark.asyncio
async def test_complete_commit_failure_propagates() -> None:
    use_cases, _, made = _fixture([_todo(1)], commit_error=TodoWriteError())

    with pytest.raises(TodoWriteError):
        await use_cases.complete(7, 1)

    assert made[0].exited == [TodoWriteError]


@pytest.mark.asyncio
async def test_every_call_opens_a_fresh_unit_of_work() -> None:
    use_cases, _, made = _fixture([_todo(1)])

    await use_cases.list_owned(7, ListTodos())
    await use_cases.list_owned(7, ListTodos())
    await use_cases.complete(7, 1)

    assert len(made) == 3 and len({id(u) for u in made}) == 3
