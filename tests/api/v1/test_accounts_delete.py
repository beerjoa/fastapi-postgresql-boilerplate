import asyncio

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DatabaseError
from sqlalchemy.ext.asyncio import AsyncSession

from tests.helpers import USER_A, bearer, fetch_user_row, signup

USERS = "/api/v1/users"
DB_ERROR = {"app_exception": "AppExceptionCase", "context": {"reason": "Database error", "code": "database_error"}}


@pytest.mark.asyncio
@pytest.mark.parametrize("fail_commit", [False, True], ids=["commits-once", "commit-rollback"])
async def test_delete_uses_database_clock_and_rolls_back_on_commit_failure(client, db, initialized_app, monkeypatch, fail_commit):
    actor = await signup(client, USER_A)
    original = AsyncSession.commit
    commits = 0

    async def commit(session):
        nonlocal commits
        commits += 1
        await session.flush()
        row = (await session.execute(text("SELECT deleted_at, updated_at, now() AS transaction_time FROM users WHERE id = :id"), {"id": actor["id"]})).one()
        assert row.deleted_at == row.updated_at == row.transaction_time
        if fail_commit:
            raise DatabaseError("synthetic statement", {}, RuntimeError("synthetic driver failure"))
        await original(session)

    monkeypatch.setattr(AsyncSession, "commit", commit)
    response = await client.delete(USERS, headers=bearer(actor["token"]))

    assert commits == 1
    assert initialized_app.state.pool.kw["bind"].pool.checkedout() == 0
    stored = fetch_user_row(db, actor["id"])
    assert stored is not None
    if fail_commit:
        assert (response.status_code, response.json()) == (500, DB_ERROR)
        assert stored["deleted_at"] is None
        assert (await client.get("/api/v1/auth/info", headers=bearer(actor["token"]))).status_code == 200
    else:
        assert response.status_code == 200
        data = response.json()["data"]
        assert data["updated_at"] == data["deleted_at"] == stored["deleted_at"].isoformat()


@pytest.mark.asyncio
@pytest.mark.parametrize(("first", "second"), [("PATCH", "DELETE"), ("DELETE", "PATCH"), ("DELETE", "DELETE"), ("CHANGE_EMAIL", "PATCH"), ("CHANGE_EMAIL", "DELETE")])
async def test_writes_serialize_on_the_same_account(client, db, monkeypatch, first, second):
    actor = await signup(client, USER_A)
    headers = bearer(actor["token"])
    original = AsyncSession.commit
    first_write = asyncio.get_running_loop().create_future()
    release = asyncio.Event()

    async def hold_first_commit(session):
        if not first_write.done():
            await session.flush()
            first_write.set_result(await session.scalar(text("SELECT pg_backend_pid()")))
            await release.wait()
        await original(session)

    new_email = "renamed@example.test"

    async def request(method):
        if method == "CHANGE_EMAIL":
            return await client.patch(USERS, headers=headers, json={"email": new_email})
        if method == "PATCH":
            return await client.patch(USERS, headers=headers, json={"username": "renamed_before_delete"})
        return await client.delete(USERS, headers=headers)

    monkeypatch.setattr(AsyncSession, "commit", hold_first_commit)
    winner = asyncio.create_task(request(first))
    waiter = None
    try:
        async with asyncio.timeout(5):
            blocker = await first_write
            waiter = asyncio.create_task(request(second))
            blocked = text("SELECT EXISTS (SELECT 1 FROM pg_stat_activity WHERE :blocker = ANY(pg_blocking_pids(pid)))")
            with db.connect().execution_options(isolation_level="AUTOCOMMIT") as observer:
                while not observer.execute(blocked, {"blocker": blocker}).scalar_one():
                    assert not waiter.done(), f"{second} must wait for the {first} row lock"
                    await asyncio.sleep(0.01)
            release.set()
            first_response, second_response = await asyncio.gather(winner, waiter)
    finally:
        release.set()
        if waiter is not None and not waiter.done():
            waiter.cancel()
        if not winner.done():
            winner.cancel()
        await asyncio.gather(*(task for task in (winner, waiter) if task is not None), return_exceptions=True)

    assert first_response.status_code == 200
    stored = fetch_user_row(db, actor["id"])
    assert stored is not None
    if first == "CHANGE_EMAIL":
        assert (second_response.status_code, second_response.json()) == (400, {"detail": "No user matched with email."})
        assert stored["email"] == new_email and stored["username"] == USER_A["username"] and stored["deleted_at"] is None
        return
    assert stored["deleted_at"] is not None
    if first == "PATCH":
        assert second_response.status_code == 200
        assert second_response.json()["data"]["username"] == stored["username"] == "renamed_before_delete"
    else:
        assert (second_response.status_code, second_response.json()) == (400, {"detail": "No user matched with email."})
        assert stored["username"] == USER_A["username"]
