"""BASE-01: the test DB guard, the Alembic-built schema, variants and isolation."""

from __future__ import annotations

import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from tests.db_target import VARIANT_CURRENT, VARIANT_HISTORICAL, UnsafeTestDatabase, validate_target
from tests.helpers import USER_A, count_users, signup

GOOD_NAME = "accounts_p0_test_abcd1234"
GOOD_URL = f"postgresql+asyncpg://runner:synthetic-pw@127.0.0.1:5999/{GOOD_NAME}"
GOOD_ENV = {"TEST_DB_URL": GOOD_URL, "TEST_DB_APPROVED_NAME": GOOD_NAME, "APP_ENV": "test"}


def _env(**changes: str | None) -> dict[str, str]:
    env = dict(GOOD_ENV)
    for key, value in changes.items():
        if value is None:
            env.pop(key, None)
        else:
            env[key] = value
    return env


def test_guard_accepts_the_approved_target() -> None:
    target = validate_target(GOOD_ENV)
    assert (target.name, target.port, target.variant) == (GOOD_NAME, 5999, VARIANT_CURRENT)
    assert "synthetic-pw" not in repr(target)


@pytest.mark.parametrize(
    "env",
    [
        pytest.param(_env(TEST_DB_URL=None), id="url-missing"),
        pytest.param(_env(TEST_DB_APPROVED_NAME=None), id="approval-missing"),
        pytest.param(_env(TEST_DB_APPROVED_NAME="accounts_p0_test_other999"), id="approval-differs"),
        pytest.param(_env(TEST_DB_URL=GOOD_URL.replace("+asyncpg", "")), id="wrong-driver"),
        pytest.param(_env(TEST_DB_URL=GOOD_URL.replace("127.0.0.1", "localhost")), id="hostname-not-numeric"),
        pytest.param(_env(TEST_DB_URL=GOOD_URL.replace("127.0.0.1", "10.0.0.5")), id="non-loopback"),
        pytest.param(_env(TEST_DB_URL=GOOD_URL.replace("127.0.0.1", "0.0.0.0")), id="unspecified-address"),
        pytest.param(_env(TEST_DB_URL=GOOD_URL.replace("127.0.0.1", "127.1")), id="short-loopback-form"),
        pytest.param(_env(TEST_DB_URL=GOOD_URL.replace(":5999", "")), id="no-port"),
        pytest.param(_env(TEST_DB_URL=GOOD_URL.replace("runner:synthetic-pw@", "")), id="no-credentials"),
        pytest.param(_env(TEST_DB_URL=GOOD_URL + "?host=db.example.test"), id="query-host-redirect"),
        pytest.param(_env(TEST_DB_URL=GOOD_URL.replace(GOOD_NAME, "postgres"), TEST_DB_APPROVED_NAME="postgres"), id="no-test-prefix"),
        pytest.param(_env(PGHOST="db.example.test"), id="PGHOST-set"),
        pytest.param(_env(PGDATABASE="postgres"), id="PGDATABASE-set"),
        pytest.param(_env(DATABASE_URL="postgresql://x"), id="DATABASE_URL-set"),
        pytest.param(_env(DB_URL="postgresql+asyncpg://u:p@127.0.0.1:1/other"), id="DB_URL-differs"),
        pytest.param(_env(APP_ENV="prod"), id="not-test-env"),
        pytest.param(_env(TEST_DB_SCHEMA_VARIANT="unknown"), id="unknown-variant"),
    ],
)
def test_guard_rejects_unapproved_targets_before_connecting(env: dict[str, str]) -> None:
    with pytest.raises(UnsafeTestDatabase) as info:
        validate_target(env)
    assert "synthetic-pw" not in str(info.value)


def test_guard_accepts_ipv6_loopback_and_same_db_url() -> None:
    url = GOOD_URL.replace("127.0.0.1", "[::1]")
    assert validate_target(_env(TEST_DB_URL=url, DB_URL=url)).port == 5999


# -- schema built by Alembic, and the two supported index variants ----------------------------


def test_alembic_schema_is_the_checked_in_revision(db) -> None:
    with db.connect() as conn:
        head = conn.execute(text("SELECT version_num FROM alembic_version")).scalar_one()
        columns = {
            r.column_name: (r.data_type, r.is_nullable)
            for r in conn.execute(text("SELECT column_name, data_type, is_nullable FROM information_schema.columns WHERE table_schema = 'public' AND table_name = 'users'"))
        }
        triggers = {r[0] for r in conn.execute(text("SELECT tgname FROM pg_trigger WHERE tgrelid = 'public.users'::regclass AND NOT tgisinternal"))}
    assert columns == {
        "id": ("integer", "NO"),
        "username": ("text", "NO"),
        "email": ("text", "NO"),
        "salt": ("text", "NO"),
        "hashed_password": ("text", "YES"),
        "created_at": ("timestamp with time zone", "NO"),
        "updated_at": ("timestamp with time zone", "YES"),
        "deleted_at": ("timestamp with time zone", "YES"),
    }
    assert triggers == {"update_user_modtime"}
    assert head == "b2437a6523e3"


def test_selected_schema_variant_indexes(db, target) -> None:
    with db.connect() as conn:
        found = {r[0]: r[1] for r in conn.execute(text("SELECT indexname, indexdef FROM pg_indexes WHERE schemaname = 'public' AND tablename = 'users'"))}
    unique = "UNIQUE " if target.variant == VARIANT_HISTORICAL else ""
    assert found["ix_users_username"].startswith(f"CREATE {unique}INDEX ix_users_username ON public.users USING btree (username)")
    assert found["ix_users_email"].startswith(f"CREATE {unique}INDEX ix_users_email ON public.users USING btree (email)")
    assert set(found) == {"users_pkey", "ix_users_username", "ix_users_email"}


def test_selected_schema_variant_enforces_duplicate_identifiers_at_the_database(db, target) -> None:
    insert = text("INSERT INTO public.users (username, email, salt) VALUES ('dup_synthetic', 'dup@example.test', 'x')")
    with db.begin() as conn:
        conn.execute(insert)
    if target.variant == VARIANT_HISTORICAL:
        with pytest.raises(IntegrityError), db.begin() as conn:
            conn.execute(insert)
    else:
        with db.begin() as conn:
            conn.execute(insert)
        assert count_users(db) == 2


# -- isolation -----------------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_isolation_writer(client, db) -> None:
    created = await signup(client, USER_A)
    assert created["id"] == 1 and count_users(db) == 1


@pytest.mark.asyncio
async def test_isolation_reader_sees_an_empty_database_and_a_restarted_sequence(client, db) -> None:
    assert count_users(db) == 0
    created = await signup(client, USER_A)  # same identifiers as the writer above, no duplicate
    assert created["id"] == 1
