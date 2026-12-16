"""TODO-02: additive ``todos`` revision on the guarded test database (both schema variants).

Clean install is proven by the session fixture (``alembic upgrade head`` on an empty database).
Upgrade of an existing database is proven here by stepping the guarded database back to the
previous revision (``todos`` is empty), seeding ``users``, and upgrading again. Nothing here
touches a database other than the approved target.
"""

from __future__ import annotations

import os
import subprocess
import sys
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from time import monotonic, sleep

import pytest
from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import text
from sqlalchemy.engine import Engine
from sqlalchemy.exc import IntegrityError

from tests.db_target import REPO_ROOT, Target, reset
from tests.helpers import USER_A, bearer, fetch_user_row, signup

PREVIOUS = "b2437a6523e3"
HEAD = "3f8d2a6c9b41"


def _alembic(target: Target, *args: str) -> subprocess.CompletedProcess[str]:
    env = {"PATH": os.environ.get("PATH", ""), "APP_ENV": "test", "DB_URL": target.async_url}  # same isolation as the guard
    return subprocess.run(
        [sys.executable, "-m", "alembic", "-c", str(REPO_ROOT / "alembic.ini"), *args],
        cwd=REPO_ROOT, env=env, capture_output=True, text=True, timeout=120, check=False,
    )  # fmt: skip


def _version(db: Engine) -> str:
    with db.connect() as conn:
        return conn.execute(text("SELECT version_num FROM alembic_version")).scalar_one()


def _users_snapshot(db: Engine) -> dict:
    """Everything about ``users`` that the new revision must leave alone."""
    with db.connect() as conn:
        rows = conn.execute(text("SELECT id, username, email, salt, hashed_password, created_at, updated_at, deleted_at FROM users ORDER BY id")).all()
        columns = conn.execute(
            text(
                "SELECT column_name, data_type, is_nullable, column_default, ordinal_position"
                " FROM information_schema.columns WHERE table_schema = 'public' AND table_name = 'users' ORDER BY ordinal_position"
            )
        ).all()
        indexes = conn.execute(text("SELECT indexname, indexdef FROM pg_indexes WHERE schemaname = 'public' AND tablename = 'users' ORDER BY indexname")).all()
        triggers = conn.execute(text("SELECT tgname, pg_get_triggerdef(oid) FROM pg_trigger WHERE tgrelid = 'public.users'::regclass AND NOT tgisinternal ORDER BY tgname")).all()
        constraints = conn.execute(text("SELECT conname, pg_get_constraintdef(oid) FROM pg_constraint WHERE conrelid = 'public.users'::regclass ORDER BY conname")).all()
        # Same relfilenode means the table and its indexes were not rewritten.
        filenodes = conn.execute(text("SELECT relname, relfilenode FROM pg_class WHERE relname = 'users' OR relname LIKE 'ix\\_users\\_%' OR relname = 'users_pkey' ORDER BY relname")).all()
    return {"rows": rows, "columns": columns, "indexes": indexes, "triggers": triggers, "constraints": constraints, "filenodes": filenodes}


def _insert_user(db: Engine, name: str, *, deleted: bool = False) -> int:
    with db.begin() as conn:
        return conn.execute(
            text("INSERT INTO users (username, email, salt, hashed_password, deleted_at) VALUES (:n, :e, 'synthetic-salt', 'synthetic-hash', CASE WHEN :d THEN now() END) RETURNING id"),
            {"n": name, "e": f"{name}@example.test", "d": deleted},
        ).scalar_one()


def _insert_todo(db: Engine, owner_id: int, title: str = "synthetic todo") -> int:
    with db.begin() as conn:
        return conn.execute(text("INSERT INTO todos (owner_id, title, created_at) VALUES (:o, :t, now()) RETURNING id"), {"o": owner_id, "t": title}).scalar_one()


@pytest.fixture
def at_head_afterwards(target: Target, db: Engine) -> Iterator[None]:
    """Tests that move the revision must leave the guarded database at head."""
    try:
        yield
    finally:
        done = _alembic(target, "upgrade", "head")
        assert done.returncode == 0, done.stderr[-500:].replace(target.password, "***")


# -- revision graph and installed structure ------------------------------------------------------


def test_single_head_chains_after_the_published_revision() -> None:
    script = ScriptDirectory.from_config(Config(str(REPO_ROOT / "alembic.ini")))
    assert script.get_heads() == [HEAD]
    assert script.get_revision(HEAD).down_revision == PREVIOUS
    assert script.get_revision(PREVIOUS).down_revision is None
    published = (REPO_ROOT / "app/database/migraions/versions/b2437a6523e3_first.py").read_text()
    assert 'revision = "b2437a6523e3"' in published and "todos" not in published  # the old file stays untouched in content


def test_clean_install_creates_the_todos_contract(db: Engine) -> None:
    assert _version(db) == HEAD
    with db.connect() as conn:
        columns = {
            r.column_name: (r.data_type, r.is_nullable, r.column_default)
            for r in conn.execute(text("SELECT column_name, data_type, is_nullable, column_default FROM information_schema.columns WHERE table_schema = 'public' AND table_name = 'todos'"))
        }
        indexes = {r[0]: r[1] for r in conn.execute(text("SELECT indexname, indexdef FROM pg_indexes WHERE schemaname = 'public' AND tablename = 'todos'"))}
        constraints = {
            r.conname: (r.contype, r.confdeltype, r.confrelid_name, r.def_)
            for r in conn.execute(
                text(
                    "SELECT conname, contype, confdeltype, confrelid::regclass::text AS confrelid_name, pg_get_constraintdef(oid) AS def_ FROM pg_constraint WHERE conrelid = 'public.todos'::regclass"
                )
            )
        }
        triggers = conn.execute(text("SELECT count(*) FROM pg_trigger WHERE tgrelid = 'public.todos'::regclass AND NOT tgisinternal")).scalar_one()
    assert set(columns) == {"id", "owner_id", "title", "created_at", "completed_at"}
    assert {k: v[:2] for k, v in columns.items()} == {
        "id": ("integer", "NO"),
        "owner_id": ("integer", "NO"),
        "title": ("text", "NO"),
        "created_at": ("timestamp with time zone", "NO"),
        "completed_at": ("timestamp with time zone", "YES"),
    }
    assert columns["id"][2].startswith("nextval(")  # auto PK
    assert columns["created_at"][2] is None and columns["completed_at"][2] is None  # the app's injected UTC clock supplies created_at
    assert indexes["ix_todos_owner_id_id"].startswith("CREATE INDEX ix_todos_owner_id_id ON public.todos USING btree (owner_id, id)")
    assert set(indexes) == {"todos_pkey", "ix_todos_owner_id_id"}
    assert set(constraints) == {"todos_pkey", "fk_todos_owner_id_users"}
    assert constraints["todos_pkey"][0] == "p"
    kind, delete_action, referenced, definition = constraints["fk_todos_owner_id_users"]
    assert (kind, delete_action, referenced) == ("f", "r", "users")  # 'r' = RESTRICT
    assert definition == "FOREIGN KEY (owner_id) REFERENCES users(id) ON DELETE RESTRICT"
    assert triggers == 0


# -- owner FK -------------------------------------------------------------------------------------


def test_owner_fk_rejects_a_nonexistent_owner(db: Engine) -> None:
    owner = _insert_user(db, "fk_owner")
    assert _insert_todo(db, owner) == 1
    with pytest.raises(IntegrityError) as info, db.begin() as conn:
        conn.execute(text("INSERT INTO todos (owner_id, title, created_at) VALUES (:o, 'orphan', now())"), {"o": owner + 1000})
    assert "fk_todos_owner_id_users" in str(info.value.orig)
    with db.connect() as conn:
        assert conn.execute(text("SELECT count(*) FROM todos")).scalar_one() == 1


def test_physical_delete_of_an_owner_with_todos_is_restricted(db: Engine) -> None:
    owner = _insert_user(db, "restricted_owner")
    free = _insert_user(db, "free_user")
    _insert_todo(db, owner)
    with pytest.raises(IntegrityError) as info, db.begin() as conn:
        conn.execute(text("DELETE FROM users WHERE id = :id"), {"id": owner})
    assert "fk_todos_owner_id_users" in str(info.value.orig)
    with db.begin() as conn:  # no todos, so the physical delete of an unreferenced account stays possible
        assert conn.execute(text("DELETE FROM users WHERE id = :id"), {"id": free}).rowcount == 1
    with db.connect() as conn:
        assert conn.execute(text("SELECT count(*) FROM users WHERE id = :id"), {"id": owner}).scalar_one() == 1
        assert conn.execute(text("SELECT count(*) FROM todos WHERE owner_id = :id"), {"id": owner}).scalar_one() == 1


def test_guarded_reset_clears_both_tables_without_cascade(db: Engine) -> None:
    _insert_todo(db, _insert_user(db, "reset_owner"))
    reset(db)
    with db.connect() as conn:
        assert conn.execute(text("SELECT (SELECT count(*) FROM users), (SELECT count(*) FROM todos)")).one() == (0, 0)
    assert _insert_user(db, "after_reset") == 1 and _insert_todo(db, 1) == 1  # identities restarted


# -- upgrade of an existing database, rollback behaviour ----------------------------------------


def test_upgrade_of_an_existing_database_leaves_users_unchanged(db: Engine, target: Target, at_head_afterwards: None) -> None:
    down = _alembic(target, "downgrade", PREVIOUS)  # todos is empty, so this is the allowed step back
    assert down.returncode == 0, down.stderr[-500:].replace(target.password, "***")
    assert _version(db) == PREVIOUS
    with db.connect() as conn:
        assert conn.execute(text("SELECT to_regclass('public.todos')")).scalar_one() is None
    _insert_user(db, "existing_active")
    _insert_user(db, "existing_deleted", deleted=True)
    with db.begin() as conn:  # an UPDATE fires the users trigger so updated_at is populated in the snapshot
        conn.execute(text("UPDATE users SET username = 'existing_active_renamed' WHERE username = 'existing_active'"))
    before = _users_snapshot(db)
    assert len(before["rows"]) == 2

    up = _alembic(target, "upgrade", "head")
    assert up.returncode == 0, up.stderr[-500:].replace(target.password, "***")
    assert _version(db) == HEAD
    assert _users_snapshot(db) == before  # rows, columns, indexes (either variant), trigger, constraints, no table rewrite
    with db.connect() as conn:
        assert conn.execute(text("SELECT to_regclass('public.todos')")).scalar_one() is not None
        assert conn.execute(text("SELECT count(*) FROM todos")).scalar_one() == 0

    again = _alembic(target, "upgrade", "head")  # re-running is a no-op
    assert again.returncode == 0 and _version(db) == HEAD
    assert _users_snapshot(db) == before


@pytest.mark.usefixtures("at_head_afterwards")
def test_downgrade_refuses_to_drop_stored_todos(db: Engine, target: Target) -> None:
    _insert_todo(db, _insert_user(db, "kept_owner"), "must survive")
    down = _alembic(target, "downgrade", PREVIOUS)
    assert down.returncode != 0 and "refusing to drop todos" in down.stderr
    assert _version(db) == HEAD  # the failed step did not move the revision (transactional DDL)
    with db.connect() as conn:
        assert conn.execute(text("SELECT title FROM todos")).scalar_one() == "must survive"


def test_downgrade_preserves_todo_committed_while_the_migration_waits(db: Engine, target: Target, at_head_afterwards: None) -> None:
    owner = _insert_user(db, "concurrent_owner")
    with ThreadPoolExecutor(max_workers=1) as executor, db.begin() as writer:
        pid = writer.execute(text("SELECT pg_backend_pid()")).scalar_one()
        writer.execute(text("INSERT INTO todos (owner_id, title, created_at) VALUES (:owner, 'in flight', now())"), {"owner": owner})
        pending = executor.submit(_alembic, target, "downgrade", PREVIOUS)
        with db.connect().execution_options(isolation_level="AUTOCOMMIT") as observer:
            deadline = monotonic() + 5
            while not observer.execute(
                text("SELECT EXISTS (SELECT 1 FROM pg_stat_activity WHERE datname = current_database() AND :pid = ANY(pg_blocking_pids(pid)))"),
                {"pid": pid},
            ).scalar_one():
                assert not pending.done() and monotonic() < deadline, "downgrade never waited for the pending insert"
                sleep(0.02)
    down = pending.result()
    assert down.returncode != 0 and "refusing to drop todos" in down.stderr
    assert _version(db) == HEAD
    with db.connect() as conn:
        assert conn.execute(text("SELECT title FROM todos")).scalar_one() == "in flight"


# -- unchanged application on the new schema ----------------------------------------------------


@pytest.mark.asyncio
async def test_current_app_works_on_the_new_schema_and_soft_delete_keeps_todos(client, db: Engine) -> None:
    actor = await signup(client, USER_A)
    headers = bearer(actor["token"])
    todo_id = _insert_todo(db, actor["id"], "survives account deletion")

    assert (await client.get("/api/v1/auth/info", headers=headers)).status_code == 200
    assert (await client.get("/api/v1/users")).status_code == 200
    patched = await client.patch("/api/v1/users", headers=headers, json={"username": "alice_renamed"})
    assert patched.status_code == 200 and patched.json()["data"]["username"] == "alice_renamed"
    login = await client.post("/api/v1/auth/signin", json={"email": USER_A["email"], "password": USER_A["password"]})
    assert login.status_code == 200

    deleted = await client.delete("/api/v1/users", headers=headers)  # soft delete is an UPDATE, so RESTRICT is not triggered
    assert deleted.status_code == 200
    stored = fetch_user_row(db, actor["id"])
    assert stored is not None and stored["deleted_at"] is not None
    with db.connect() as conn:
        assert conn.execute(text("SELECT owner_id, title, completed_at FROM todos WHERE id = :id"), {"id": todo_id}).one() == (actor["id"], "survives account deletion", None)
