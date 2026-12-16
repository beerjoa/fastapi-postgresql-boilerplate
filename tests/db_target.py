"""Guard for the disposable PostgreSQL test database (BASE-01). Env names: see tests/conftest.py."""

from __future__ import annotations

import ipaddress
import os
import re
import subprocess
import sys
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path

from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine, make_url
from sqlalchemy.exc import ArgumentError
from sqlalchemy.pool import NullPool

NAME_RE = re.compile(r"accounts_p0_test_[a-z0-9_]{4,40}")
LOCK_KEY = 0x70305F42415345
REPO_ROOT = Path(__file__).resolve().parents[1]
VARIANT_CURRENT, VARIANT_HISTORICAL = "current", "historical_unique_indexes"
# Commit 22615f7 of b2437a6523e3 differs from the current revision only in UNIQUE ix_users_* indexes.
HISTORICAL_DDL = (
    "DROP INDEX public.ix_users_username",
    "DROP INDEX public.ix_users_email",
    "CREATE UNIQUE INDEX ix_users_username ON public.users (username)",
    "CREATE UNIQUE INDEX ix_users_email ON public.users (email)",
)


class UnsafeTestDatabase(RuntimeError):
    pass


@dataclass(frozen=True)
class Target:
    name: str
    port: int
    variant: str
    async_url: str = field(repr=False)
    sync_url: str = field(repr=False)
    password: str = field(repr=False)


def validate_target(environ) -> Target:
    """Static checks only; raises before any connection. Messages never contain the URL."""
    bad = sorted(k for k in environ if k.startswith(("PG", "ALEMBIC_")) or k == "DATABASE_URL")
    if bad or environ.get("APP_ENV", "test") != "test":
        raise UnsafeTestDatabase(f"redirecting environment is set: {bad or 'APP_ENV'}")
    raw = environ.get("TEST_DB_URL", "")
    if not raw or environ.get("DB_URL", raw) != raw:
        raise UnsafeTestDatabase("TEST_DB_URL is missing, or DB_URL differs from it")
    if not raw.isascii() or any(c in raw for c in "?# \t\r\n"):
        raise UnsafeTestDatabase("TEST_DB_URL must not contain a query, fragment or whitespace")
    try:
        url = make_url(raw)
        ip = ipaddress.ip_address(url.host or "")
    except (ArgumentError, ValueError):
        raise UnsafeTestDatabase("TEST_DB_URL is unparsable or its host is not a numeric IP") from None
    if url.drivername != "postgresql+asyncpg" or not (ip == ipaddress.ip_address("::1") or (ip.version == 4 and ip.is_loopback)):
        raise UnsafeTestDatabase("TEST_DB_URL must be postgresql+asyncpg on a numeric loopback host")
    if url.port is None or not url.username or not url.password or url.query:
        raise UnsafeTestDatabase("TEST_DB_URL needs an explicit port, user and password, and no query")
    name = url.database or ""
    if not NAME_RE.fullmatch(name) or environ.get("TEST_DB_APPROVED_NAME") != name:
        raise UnsafeTestDatabase("database name must match accounts_p0_test_* and equal TEST_DB_APPROVED_NAME")
    variant = environ.get("TEST_DB_SCHEMA_VARIANT", VARIANT_CURRENT)
    if variant not in (VARIANT_CURRENT, VARIANT_HISTORICAL):
        raise UnsafeTestDatabase("unknown TEST_DB_SCHEMA_VARIANT")
    return Target(
        name=name,
        port=url.port,
        variant=variant,
        async_url=url.render_as_string(hide_password=False),
        sync_url=url.set(drivername="postgresql+psycopg2").render_as_string(hide_password=False),
        password=url.password,
    )


@contextmanager
def provision(target: Target):
    """Verify identity, take the per-database lock, require an empty database, migrate; yields an Engine."""
    engine = create_engine(target.sync_url, poolclass=NullPool)
    lock = engine.connect().execution_options(isolation_level="AUTOCOMMIT")
    try:
        # Published container ports can differ from the server's own socket.
        identity = lock.execute(text("SELECT current_database(), current_schema()")).one()
        if identity != (target.name, "public"):
            raise UnsafeTestDatabase("live database/schema does not match the approved target")
        if not lock.execute(text("SELECT pg_try_advisory_lock(:k)"), {"k": LOCK_KEY}).scalar_one():
            raise UnsafeTestDatabase("another session is using this test database")
        leftovers = lock.execute(
            text(
                "SELECT (SELECT count(*) FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace"
                " WHERE n.nspname NOT IN ('pg_catalog', 'information_schema') AND n.nspname NOT LIKE 'pg\\_%')"
                " + (SELECT count(*) FROM pg_proc p JOIN pg_namespace n ON n.oid = p.pronamespace"
                " WHERE n.nspname NOT IN ('pg_catalog', 'information_schema'))"
                " + (SELECT count(*) FROM pg_namespace WHERE nspname NOT IN ('pg_catalog', 'information_schema', 'public')"
                " AND nspname NOT LIKE 'pg\\_%')"
            )
        ).scalar_one()
        if leftovers:
            raise UnsafeTestDatabase("initial database is not empty; use a freshly created database per run")

        env = {"PATH": os.environ.get("PATH", ""), "APP_ENV": "test", "DB_URL": target.async_url}  # nothing else can redirect
        proc = subprocess.run(
            [sys.executable, "-m", "alembic", "-c", str(REPO_ROOT / "alembic.ini"), "upgrade", "head"],
            cwd=REPO_ROOT, env=env, capture_output=True, text=True, timeout=120, check=False,
        )  # fmt: skip
        if proc.returncode:
            tail = "\n".join(proc.stderr.replace(target.password, "***").splitlines()[-15:])
            raise UnsafeTestDatabase(f"alembic upgrade head failed:\n{tail}")
        if target.variant == VARIANT_HISTORICAL:
            with engine.begin() as conn:
                for ddl in HISTORICAL_DDL:
                    conn.execute(text(ddl))
        yield engine
    finally:
        lock.close()
        engine.dispose()


def reset(engine: Engine) -> None:
    with engine.begin() as conn:
        conn.execute(text("TRUNCATE TABLE public.todos, public.users RESTART IDENTITY"))  # explicit list, never CASCADE
