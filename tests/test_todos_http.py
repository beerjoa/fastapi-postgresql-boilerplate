"""TODO-01: HTTP mapping of the unmounted ``todos`` router.

The router is mounted on an isolated mini app with stock FastAPI handlers, fake ports and a fake owner resolver. ``app.main`` and the real
authentication are not involved (TODO-03). The real app's HTTPException handler is not exercised here.
"""

from __future__ import annotations

import json
from collections.abc import AsyncGenerator
from datetime import UTC, datetime, timedelta

import pytest
import pytest_asyncio
from fastapi import FastAPI, HTTPException, Request
from httpx import ASGITransport, AsyncClient

from app.modules.todos.application.ports import TodoReadError, TodoWriteError
from app.modules.todos.application.use_cases import TodoUseCases
from app.modules.todos.domain.model import Todo, TodoTitle
from app.modules.todos.presentation.v1.router import create_router

T0 = datetime(2024, 1, 2, 3, 4, 5, tzinfo=UTC)
T1 = T0 + timedelta(hours=1)
TOKEN = "Bearer good-token"
PREFIX = "/api/v1/todos"
SECRET = "do-not-leak-4f9c"


class FakeRepository:
    def __init__(self, rows: list[Todo], fail: Exception | None = None) -> None:
        self.rows = rows
        self.fail = fail
        self.calls: list[tuple] = []

    async def add(self, todo: Todo) -> Todo:
        self.calls.append(("add", todo.owner_id))
        if self.fail:
            raise self.fail
        saved = Todo(id=len(self.rows) + 1, owner_id=todo.owner_id, title=todo.title, created_at=todo.created_at)
        self.rows.append(saved)
        return saved

    async def list_owned(self, owner_id: int, skip: int, limit: int) -> list[Todo]:
        self.calls.append(("list_owned", owner_id, skip, limit))
        if self.fail:
            raise self.fail
        return sorted((t for t in self.rows if t.owner_id == owner_id), key=lambda t: t.id or 0, reverse=True)[skip : skip + limit]

    async def get_owned_for_update(self, owner_id: int, todo_id: int) -> Todo | None:
        self.calls.append(("get_owned_for_update", owner_id, todo_id))
        if self.fail:
            raise self.fail
        return next((t for t in self.rows if t.owner_id == owner_id and t.id == todo_id), None)

    async def save_completion(self, todo: Todo) -> None:
        self.calls.append(("save_completion", todo.owner_id, todo.id))
        if self.fail:
            raise self.fail


class FakeUnitOfWork:
    def __init__(self, repository: FakeRepository, log: list[str]) -> None:
        self.todos = repository
        self._log = log

    async def __aenter__(self) -> FakeUnitOfWork:
        self._log.append("enter")
        return self

    async def __aexit__(self, *exc) -> None:
        self._log.append("exit")

    async def commit(self) -> None:
        self._log.append("commit")


class Harness:
    def __init__(self, rows: list[Todo] | None = None, fail: Exception | None = None) -> None:
        self.repository = FakeRepository(rows or [], fail)
        self.log: list[str] = []
        self.owner_resolutions = 0
        self.clock_values = iter([T1, T1 + timedelta(days=1), T1 + timedelta(days=2)])

        use_cases = TodoUseCases(lambda: FakeUnitOfWork(self.repository, self.log), lambda: next(self.clock_values))

        def get_todos(request: Request) -> TodoUseCases:
            return use_cases

        async def current_owner_id(request: Request) -> int:
            self.owner_resolutions += 1
            header = request.headers.get("authorization")
            if header == TOKEN:
                return 7
            if header == "Bearer other-token":
                return 8
            if header == "Bearer broken":
                raise RuntimeError("the owner resolver failed")
            raise HTTPException(status_code=401, detail="Not authenticated", headers={"WWW-Authenticate": "Bearer"})

        self.app = FastAPI()
        self.app.include_router(create_router(get_todos, current_owner_id), prefix=PREFIX)


def _todo(n: int, owner_id: int = 7, completed_at: datetime | None = None) -> Todo:
    return Todo(id=n, owner_id=owner_id, title=TodoTitle(f"todo {n}"), created_at=T0, completed_at=completed_at)


def _client(harness: Harness, raise_app_exceptions: bool = True) -> AsyncClient:
    return AsyncClient(transport=ASGITransport(harness.app, raise_app_exceptions=raise_app_exceptions), base_url="http://test")


@pytest_asyncio.fixture
async def harness() -> AsyncGenerator[Harness]:
    yield Harness([_todo(1), _todo(2, completed_at=T0), _todo(3, owner_id=8)])


AUTH = {"Authorization": TOKEN}


# --------------------------------------------------------------------------- contract surface


def test_router_exposes_exactly_the_three_documented_routes() -> None:
    schema = Harness().app.openapi()

    assert {path: sorted(ops) for path, ops in schema["paths"].items()} == {PREFIX: ["get", "post"], f"{PREFIX}/{{todo_id}}/complete": ["post"]}
    assert "owner_id" not in json.dumps(schema)  # not a parameter, body field or response field
    assert schema["components"]["schemas"]["CreateTodoBody"]["required"] == ["title"]
    assert set(schema["components"]["schemas"]["CreateTodoBody"]["properties"]) == {"title"}
    params = {p["name"]: p for p in schema["paths"][PREFIX]["get"]["parameters"]}
    assert params["skip"]["schema"]["minimum"] == 0 and params["skip"]["schema"]["default"] == 0
    assert params["limit"]["schema"]["minimum"] == 1 and params["limit"]["schema"]["maximum"] == 100 and params["limit"]["schema"]["default"] == 50
    (todo_id,) = schema["paths"][f"{PREFIX}/{{todo_id}}/complete"]["post"]["parameters"]
    assert todo_id["name"] == "todo_id" and todo_id["schema"]["exclusiveMinimum"] == 0
    assert "requestBody" not in schema["paths"][f"{PREFIX}/{{todo_id}}/complete"]["post"]
    assert schema["paths"][PREFIX]["post"]["responses"].keys() >= {"201", "401", "422", "500"}


# --------------------------------------------------------------------------- create


@pytest.mark.asyncio
async def test_create_returns_201_with_the_envelope_and_public_fields_only(harness: Harness) -> None:
    async with _client(harness) as client:
        response = await client.post(PREFIX, json={"title": "  buy milk "}, headers=AUTH)

    assert response.status_code == 201
    body = response.json()
    assert set(body) == {"message", "data"} and isinstance(body["message"], str)
    assert body["data"] == {"id": 4, "title": "buy milk", "created_at": "2024-01-02T04:04:05Z", "completed_at": None}
    assert harness.repository.calls == [("add", 7)] and harness.log == ["enter", "commit", "exit"]


@pytest.mark.asyncio
async def test_a_body_owner_id_is_ignored_in_favor_of_the_authenticated_owner(harness: Harness) -> None:
    async with _client(harness) as client:
        response = await client.post(PREFIX, json={"title": "t", "owner_id": 8, "ownerId": 8}, headers=AUTH)

    assert response.status_code == 201 and "owner_id" not in response.text
    assert harness.repository.calls == [("add", 7)] and harness.repository.rows[-1].owner_id == 7


@pytest.mark.asyncio
@pytest.mark.parametrize("title", ["", "   ", SECRET + "x" * 121], ids=["empty", "blank", "too-long"])
async def test_invalid_title_is_422_without_echoing_the_input_and_writes_nothing(harness: Harness, title: str) -> None:
    async with _client(harness) as client:
        response = await client.post(PREFIX, json={"title": title}, headers=AUTH)

    assert response.status_code == 422
    (error,) = response.json()["detail"]
    assert error["loc"] == ["body", "title"] and "1-120" in error["msg"]
    assert SECRET not in response.text
    assert harness.repository.calls == [] and harness.log == []


@pytest.mark.asyncio
@pytest.mark.parametrize("payload", [{}, {"title": None}, {"title": 5}, []])
async def test_malformed_create_bodies_are_422(harness: Harness, payload) -> None:
    async with _client(harness) as client:
        response = await client.post(PREFIX, json=payload, headers=AUTH)

    assert response.status_code == 422 and harness.log == []


@pytest.mark.asyncio
async def test_wrong_type_create_body_is_422_with_only_allowlisted_fields(harness: Harness) -> None:
    async with _client(harness) as client:
        response = await client.post(PREFIX, json={"title": {"note": "ordinary-value"}}, headers=AUTH)

    assert response.status_code == 422
    (error,) = response.json()["detail"]
    assert set(error) == {"type", "loc", "msg"}
    assert error["loc"] == ["body", "title"]
    assert "ordinary-value" not in response.text
    assert harness.repository.calls == [] and harness.log == []


# --------------------------------------------------------------------------- list


@pytest.mark.asyncio
async def test_list_returns_only_the_callers_todos_newest_first(harness: Harness) -> None:
    async with _client(harness) as client:
        response = await client.get(PREFIX, headers=AUTH)
        other = await client.get(PREFIX, headers={"Authorization": "Bearer other-token"})

    body = response.json()
    assert response.status_code == 200 and set(body) == {"message", "data"}
    assert body["data"] == [
        {"id": 2, "title": "todo 2", "created_at": "2024-01-02T03:04:05Z", "completed_at": "2024-01-02T03:04:05Z"},
        {"id": 1, "title": "todo 1", "created_at": "2024-01-02T03:04:05Z", "completed_at": None},
    ]
    assert [t["id"] for t in other.json()["data"]] == [3]
    assert harness.repository.calls[0] == ("list_owned", 7, 0, 50)
    assert "commit" not in harness.log


@pytest.mark.asyncio
async def test_list_forwards_paging_and_an_empty_result_is_200_with_an_empty_array(harness: Harness) -> None:
    async with _client(harness) as client:
        response = await client.get(PREFIX, params={"skip": 5, "limit": 100}, headers=AUTH)

    assert response.status_code == 200 and response.json()["data"] == []
    assert harness.repository.calls == [("list_owned", 7, 5, 100)]


@pytest.mark.asyncio
@pytest.mark.parametrize("params", [{"skip": -1}, {"limit": 0}, {"limit": 101}, {"skip": "x"}, {"limit": "x"}])
async def test_list_paging_violations_are_422_and_never_reach_storage(harness: Harness, params: dict) -> None:
    async with _client(harness) as client:
        response = await client.get(PREFIX, params=params, headers=AUTH)

    assert response.status_code == 422 and harness.log == []


# --------------------------------------------------------------------------- complete


@pytest.mark.asyncio
async def test_complete_returns_200_and_repeating_it_returns_the_same_time(harness: Harness) -> None:
    async with _client(harness) as client:
        first = await client.post(f"{PREFIX}/1/complete", headers=AUTH)
        again = await client.post(f"{PREFIX}/1/complete", headers=AUTH)

    assert first.status_code == again.status_code == 200
    assert first.json()["data"] == {"id": 1, "title": "todo 1", "created_at": "2024-01-02T03:04:05Z", "completed_at": "2024-01-02T04:04:05Z"}
    assert again.json() == first.json()
    assert harness.log == ["enter", "commit", "exit", "enter", "exit"]  # the repeat does not commit


@pytest.mark.asyncio
@pytest.mark.parametrize("todo_id", [99, 3], ids=["missing", "owned-by-someone-else"])
async def test_missing_and_foreign_todos_get_the_same_404(harness: Harness, todo_id: int) -> None:
    async with _client(harness) as client:
        response = await client.post(f"{PREFIX}/{todo_id}/complete", headers=AUTH)

    assert response.status_code == 404 and response.json() == {"detail": "Todo not found"}
    assert "commit" not in harness.log and harness.repository.rows[2].completed_at is None


@pytest.mark.asyncio
@pytest.mark.parametrize("todo_id", ["0", "-1", "abc", "1.5"])
async def test_invalid_path_ids_are_422(harness: Harness, todo_id: str) -> None:
    async with _client(harness) as client:
        response = await client.post(f"{PREFIX}/{todo_id}/complete", headers=AUTH)

    assert response.status_code == 422 and harness.log == []


# --------------------------------------------------------------------------- authentication boundary


@pytest.mark.asyncio
@pytest.mark.parametrize("method,path", [("post", PREFIX), ("get", PREFIX), ("post", f"{PREFIX}/1/complete")])
async def test_every_route_resolves_the_owner_first_and_a_401_keeps_its_bearer_challenge(harness: Harness, method: str, path: str) -> None:
    async with _client(harness) as client:
        response = await getattr(client, method)(path, **({"json": {"title": "t"}} if method == "post" and path == PREFIX else {}))

    assert response.status_code == 401 and response.headers["www-authenticate"] == "Bearer"
    assert response.json() == {"detail": "Not authenticated"}
    assert harness.owner_resolutions == 1 and harness.log == []  # storage was never opened


@pytest.mark.asyncio
async def test_an_unauthenticated_request_gets_401_before_input_validation(harness: Harness) -> None:
    async with _client(harness) as client:
        response = await client.post(PREFIX, json={"title": ""})
        paged = await client.get(PREFIX, params={"limit": 0})

    assert response.status_code == paged.status_code == 401


@pytest.mark.asyncio
async def test_malformed_json_is_rejected_before_owner_resolution(harness: Harness) -> None:
    async with _client(harness) as client:
        response = await client.post(PREFIX, content="{bad", headers={"Content-Type": "application/json"})

    assert response.status_code == 422
    assert response.json()["detail"][0]["type"] == "json_invalid"
    assert harness.owner_resolutions == 0 and harness.log == []


@pytest.mark.asyncio
async def test_a_failing_owner_resolver_is_not_turned_into_an_auth_or_not_found_response(harness: Harness) -> None:
    async with _client(harness) as client:
        with pytest.raises(RuntimeError, match="the owner resolver failed"):
            await client.get(PREFIX, headers={"Authorization": "Bearer broken"})

    assert harness.log == []


# --------------------------------------------------------------------------- storage failures


@pytest.mark.asyncio
@pytest.mark.parametrize("error", [TodoReadError(), TodoWriteError()], ids=type)
@pytest.mark.parametrize("method,path", [("post", PREFIX), ("get", PREFIX), ("post", f"{PREFIX}/1/complete")])
async def test_database_failures_are_a_safe_500_not_an_auth_or_not_found_response(error: Exception, method: str, path: str) -> None:
    harness = Harness([_todo(1)], fail=error)
    async with _client(harness) as client:
        response = await getattr(client, method)(path, headers=AUTH, **({"json": {"title": "t"}} if method == "post" and path == PREFIX else {}))

    assert response.status_code == 500 and response.json() == {"detail": "Database error"}
    assert "commit" not in harness.log
