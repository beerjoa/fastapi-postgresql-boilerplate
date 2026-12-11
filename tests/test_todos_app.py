import asyncio
from datetime import datetime, timedelta

import pytest
from sqlalchemy import text
from sqlalchemy.engine import Engine

from app.modules.accounts.application.ports import AccountReadError
from tests.helpers import USER_A, USER_B, bearer, signup

TODOS = "/api/v1/todos"


@pytest.mark.asyncio
@pytest.mark.parametrize("method,path,body", [("POST", TODOS, {"title": "a todo"}), ("GET", TODOS, None), ("POST", f"{TODOS}/1/complete", None)])
async def test_mounted_todos_require_bearer_authentication(client, method, path, body) -> None:
    for headers in ({}, {"Authorization": "Basic invalid"}, bearer("invalid")):
        response = await client.request(method, path, json=body, headers=headers)
        assert response.status_code == 401
        assert response.headers["WWW-Authenticate"] == "Bearer"
        assert response.json() == {"detail": "Invalid credentials"}
    legacy = await client.get("/api/v1/auth/info")
    assert legacy.status_code == 403
    assert "WWW-Authenticate" not in legacy.headers


@pytest.mark.asyncio
async def test_mounted_todos_use_the_authenticated_owner_and_survive_account_deletion(client, db: Engine) -> None:
    alice = await signup(client, USER_A)
    bob = await signup(client, USER_B)
    alice_headers, bob_headers = bearer(alice["token"], "Bearer"), bearer(bob["token"])
    assert (await client.get(TODOS, headers=bob_headers)).json()["data"] == []
    for endpoint, payload in ((TODOS, {"title": "   "}), (TODOS, {"title": "x" * 121})):
        invalid = await client.post(endpoint, headers=alice_headers, json=payload)
        assert invalid.status_code == 422 and set(invalid.json()) == {"detail"}
    assert (await client.get(TODOS, headers=alice_headers, params={"limit": 0})).status_code == 422
    assert (await client.post(f"{TODOS}/0/complete", headers=alice_headers)).status_code == 422
    assert (await client.get(TODOS, headers=alice_headers)).json()["data"] == []

    created = await client.post(TODOS, headers=alice_headers, json={"title": "  keep this  ", "owner_id": bob["id"]})
    assert created.status_code == 201
    todo = created.json()["data"]
    assert set(todo) == {"id", "title", "created_at", "completed_at"}
    assert todo["title"] == "keep this" and todo["completed_at"] is None
    assert datetime.fromisoformat(todo["created_at"]).utcoffset() == timedelta(0)
    todo_id = todo["id"]
    second = await client.post(TODOS, headers=alice_headers, json={"title": "another todo"})
    assert second.status_code == 201
    assert (await client.get(TODOS, headers=alice_headers, params={"skip": 1, "limit": 1})).json()["data"] == [todo]
    assert (await client.get(TODOS, headers=bob_headers)).json()["data"] == []
    foreign = await client.post(f"{TODOS}/{todo_id}/complete", headers=bob_headers)
    missing = await client.post(f"{TODOS}/2147483647/complete", headers=bob_headers)
    assert foreign.status_code == missing.status_code == 404
    assert foreign.json() == missing.json()

    assert (await client.delete("/api/v1/users", headers=bearer(alice["token"]))).status_code == 200
    for method, path, body in (("POST", TODOS, {"title": "blocked"}), ("GET", TODOS, None), ("POST", f"{TODOS}/{todo_id}/complete", None)):
        blocked = await client.request(method, path, json=body, headers=alice_headers)
        assert blocked.status_code == 401 and blocked.headers["WWW-Authenticate"] == "Bearer"
    with db.connect() as conn:
        rows = conn.execute(text("SELECT owner_id, title, completed_at FROM todos ORDER BY id")).all()
    assert rows == [(alice["id"], "keep this", None), (alice["id"], "another todo", None)]


@pytest.mark.asyncio
async def test_mounted_todos_require_the_token_email_to_match_the_active_account(client) -> None:
    alice = await signup(client, USER_A)
    original = bearer(alice["token"])
    email = "new-alice@example.test"
    assert (await client.patch("/api/v1/users", headers=original, json={"email": email})).status_code == 200
    rejected = await client.get(TODOS, headers=original)
    assert rejected.status_code == 401 and rejected.headers["WWW-Authenticate"] == "Bearer"
    signed_in = await client.post("/api/v1/auth/signin", json={"email": email, "password": USER_A["password"]})
    assert signed_in.status_code == 200
    token = signed_in.json()["data"]["token"]["access_token"]
    assert (await client.get(TODOS, headers=bearer(token))).status_code == 200


@pytest.mark.asyncio
async def test_authentication_storage_failure_is_a_safe_500(client, initialized_app, monkeypatch) -> None:
    async def unavailable(token: str) -> None:
        raise AccountReadError() from RuntimeError("internal driver text")

    monkeypatch.setattr(initialized_app.state.account_use_cases, "authenticate_principal", unavailable)
    response = await client.get(TODOS, headers=bearer("synthetic"))
    assert response.status_code == 500
    assert response.json() == {"detail": "Database error"}
    assert "WWW-Authenticate" not in response.headers


@pytest.mark.asyncio
async def test_concurrent_http_completion_keeps_the_first_persisted_time(client, db: Engine) -> None:
    actor = await signup(client, USER_A)
    headers = bearer(actor["token"])
    created = await client.post(TODOS, headers=headers, json={"title": "complete once"})
    assert created.status_code == 201
    todo_id = created.json()["data"]["id"]
    path = f"{TODOS}/{todo_id}/complete"
    tasks = []
    try:
        with db.begin() as lock, db.connect().execution_options(isolation_level="AUTOCOMMIT") as observer:
            lock.execute(text("SELECT id FROM todos WHERE id = :id FOR UPDATE"), {"id": todo_id})
            tasks = [asyncio.create_task(client.post(path, headers=headers)) for _ in range(2)]
            async with asyncio.timeout(5):
                while observer.execute(text("SELECT count(*) FROM pg_stat_activity WHERE datname = current_database() AND wait_event_type = 'Lock'")).scalar_one() < 2:
                    await asyncio.sleep(0.02)
    finally:
        done = await asyncio.wait_for(asyncio.gather(*tasks), timeout=10)
    assert [response.status_code for response in done] == [200, 200]
    assert done[0].json() == done[1].json()
    completed_at = datetime.fromisoformat(done[0].json()["data"]["completed_at"])
    assert completed_at.utcoffset() == timedelta(0)
    assert (await client.post(path, headers=headers)).json() == done[0].json()
    with db.connect() as conn:
        persisted = conn.execute(text("SELECT completed_at FROM todos WHERE id = :id"), {"id": todo_id}).scalar_one()
    assert persisted == completed_at
