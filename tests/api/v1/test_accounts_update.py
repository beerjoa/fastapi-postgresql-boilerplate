import asyncio
from datetime import datetime

import pytest
from sqlalchemy import event, text
from sqlalchemy.exc import DatabaseError
from sqlalchemy.ext.asyncio import AsyncSession

from tests.db_target import VARIANT_HISTORICAL
from tests.helpers import USER_A, USER_B, bearer, fetch_user_row, signup

pytestmark = pytest.mark.asyncio
USERS = "/api/v1/users"
DB_ERROR = {"app_exception": "AppExceptionCase", "context": {"reason": "Database error", "code": "database_error"}}


def stored_update_time(db, account_id):
    with db.connect() as connection:
        return connection.execute(text("SELECT updated_at FROM users WHERE id = :id"), {"id": account_id}).scalar_one()


async def test_patch_uses_the_authenticated_account_and_returns_the_db_update_time(client, db):
    actor = await signup(client, USER_A)
    other = await signup(client, USER_B)
    other_update_time = stored_update_time(db, other["id"])
    headers = bearer(actor["token"])
    first = await client.patch(USERS, headers=headers, json={"username": "first_rename"})
    assert first.status_code == 200
    old_update_time = stored_update_time(db, actor["id"])
    assert old_update_time is not None

    same = await client.patch(USERS, headers=headers, json={"username": "first_rename"})
    assert same.status_code == 200
    assert stored_update_time(db, actor["id"]) == old_update_time

    response = await client.patch(USERS, headers=headers, json={"id": other["id"], "username": "renamed_actor"})
    assert response.status_code == 200
    account = response.json()["data"]
    assert (account["id"], account["username"]) == (actor["id"], "renamed_actor")
    assert account["updated_at"].endswith("Z")
    assert old_update_time < datetime.fromisoformat(account["updated_at"]) == stored_update_time(db, actor["id"])
    untouched = fetch_user_row(db, other["id"])
    assert untouched is not None and untouched["username"] == USER_B["username"]
    assert stored_update_time(db, other["id"]) == other_update_time


async def test_patch_null_identifier_rolls_back_a_valid_change_in_the_same_body(client, db):
    actor = await signup(client, USER_A)
    old_update_time = stored_update_time(db, actor["id"])

    response = await client.patch(USERS, headers=bearer(actor["token"]), json={"email": None, "username": "renamed_actor"})

    assert (response.status_code, response.json()) == (500, DB_ERROR)
    stored = fetch_user_row(db, actor["id"])
    assert stored is not None
    assert (stored["username"], stored["email"]) == (USER_A["username"], USER_A["email"])
    assert stored_update_time(db, actor["id"]) == old_update_time


async def test_patch_duplicate_identifier_follows_the_db_schema(client, db, target):
    actor = await signup(client, USER_A)
    await signup(client, USER_B)

    response = await client.patch(USERS, headers=bearer(actor["token"]), json={"username": USER_B["username"]})

    stored = fetch_user_row(db, actor["id"])
    assert stored is not None
    if target.variant == VARIANT_HISTORICAL:
        assert (response.status_code, response.json()) == (500, DB_ERROR)
        assert stored["username"] == USER_A["username"]
    else:
        assert response.status_code == 200
        assert response.json()["data"]["username"] == USER_B["username"]
        assert stored["username"] == USER_B["username"]


async def test_patch_rechecks_active_state_after_waiting_for_the_row_lock(client, db):
    actor = await signup(client, USER_A)
    pending = None
    try:
        with db.begin() as concurrent_delete:
            blocker_pid = concurrent_delete.execute(text("SELECT pg_backend_pid()")).scalar_one()
            concurrent_delete.execute(text("UPDATE users SET deleted_at = now() WHERE id = :id"), {"id": actor["id"]})
            pending = asyncio.create_task(client.patch(USERS, headers=bearer(actor["token"]), json={"username": "too_late"}))
            blocked_by_delete = text("SELECT EXISTS (SELECT 1 FROM pg_stat_activity WHERE :blocker = ANY(pg_blocking_pids(pid)))")
            with db.connect().execution_options(isolation_level="AUTOCOMMIT") as observer:
                async with asyncio.timeout(5):
                    while not observer.execute(blocked_by_delete, {"blocker": blocker_pid}).scalar_one():
                        assert not pending.done(), "PATCH must wait for the row lock"
                        await asyncio.sleep(0.01)
        response = await asyncio.wait_for(pending, timeout=5)
    finally:
        if pending is not None and not pending.done():
            pending.cancel()
            await asyncio.gather(pending, return_exceptions=True)

    assert (response.status_code, response.json()) == (400, {"detail": "No user matched with email."})
    stored = fetch_user_row(db, actor["id"])
    assert stored is not None and stored["deleted_at"] is not None
    assert stored["username"] == USER_A["username"]


@pytest.mark.parametrize("fail_commit", [False, True], ids=["commits-once", "commit-rollback"])
async def test_patch_commits_once_or_rolls_back_on_commit_failure(client, db, initialized_app, monkeypatch, fail_commit):
    actor = await signup(client, USER_A)
    original = AsyncSession.commit
    commits = 0

    async def commit(session):
        nonlocal commits
        commits += 1
        if fail_commit:
            await session.flush()
            name_in_transaction = await session.scalar(text("SELECT username FROM users WHERE id = :id"), {"id": actor["id"]})
            assert name_in_transaction == "renamed_actor"
            raise DatabaseError("synthetic statement", {}, RuntimeError("synthetic driver failure"))
        await original(session)

    monkeypatch.setattr(AsyncSession, "commit", commit)

    response = await client.patch(USERS, headers=bearer(actor["token"]), json={"username": "renamed_actor"})

    assert commits == 1
    stored = fetch_user_row(db, actor["id"])
    assert stored is not None
    if fail_commit:
        assert (response.status_code, response.json()) == (500, DB_ERROR)
        assert stored["username"] == USER_A["username"]
    else:
        assert response.status_code == 200
        assert stored["username"] == "renamed_actor"
    assert initialized_app.state.pool.kw["bind"].pool.checkedout() == 0


@pytest.mark.parametrize(
    "body",
    [{}, {"username": USER_A["username"], "email": USER_A["email"]}, {"password": None}, {"password": ""}],
    ids=["empty-body", "same-values", "null-credential", "empty-credential"],
)
async def test_patch_that_changes_nothing_commits_once_without_an_update(client, db, initialized_app, monkeypatch, body):
    actor = await signup(client, USER_A)
    before_row = fetch_user_row(db, actor["id"])
    before_time = stored_update_time(db, actor["id"])
    original = AsyncSession.commit
    commits = 0
    statements = []

    async def commit(session):
        nonlocal commits
        commits += 1
        await original(session)

    monkeypatch.setattr(AsyncSession, "commit", commit)
    engine = initialized_app.state.pool.kw["bind"].sync_engine

    def record(conn, cursor, statement, *args):
        statements.append(statement)

    event.listen(engine, "before_cursor_execute", record)
    try:
        response = await client.patch(USERS, headers=bearer(actor["token"]), json=body)
    finally:
        event.remove(engine, "before_cursor_execute", record)

    assert response.status_code == 200
    assert response.json()["data"]["username"] == USER_A["username"]
    assert commits == 1
    assert not [s for s in statements if s.lstrip().upper().startswith("UPDATE")]
    assert fetch_user_row(db, actor["id"]) == before_row
    assert stored_update_time(db, actor["id"]) == before_time
    assert initialized_app.state.pool.kw["bind"].pool.checkedout() == 0
