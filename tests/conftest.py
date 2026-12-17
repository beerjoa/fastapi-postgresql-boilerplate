"""Test harness: real app lifespan on a guarded, disposable PostgreSQL database.

See ``tests/db_target.py`` for the guard rules. Required environment:

    TEST_DB_URL=postgresql+asyncpg://<user>:<password>@127.0.0.1:<port>/accounts_p0_test_<suffix>
    TEST_DB_APPROVED_NAME=accounts_p0_test_<suffix>        (must equal the name in the URL)
    TEST_DB_SCHEMA_VARIANT=current | historical_unique_indexes   (optional)
    TEST_ORDER=reverse                                      (optional, reverses execution order)

The database must already exist and be empty. Each test starts from an empty
``users`` table (function-level reset) and a fresh app/engine that is disposed
afterwards.
"""

from __future__ import annotations

import logging
import os
from collections.abc import AsyncGenerator, Iterator

import pytest
import pytest_asyncio
from asgi_lifespan import LifespanManager
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from sqlalchemy.engine import Engine

from tests.db_target import Target, provision, reset, validate_target

if os.environ.get("APP_ENV", "test") != "test":  # never mask an external environment selection
    raise RuntimeError("APP_ENV is set to a non-test value; refusing to run")
os.environ["APP_ENV"] = "test"


def pytest_collection_modifyitems(config, items) -> None:
    if os.environ.get("TEST_ORDER") == "reverse":
        items.reverse()


@pytest.fixture(scope="session")
def target() -> Target:
    return validate_target(os.environ)  # fails here, before any connection


@pytest.fixture(scope="session")
def test_db(target: Target) -> Iterator[Engine]:
    """Lock, require an empty database, migrate with Alembic. Runs once per session."""
    with provision(target) as engine:
        os.environ["DB_URL"] = target.async_url  # read by app settings
        try:
            yield engine
        finally:
            os.environ.pop("DB_URL", None)


@pytest.fixture
def db(test_db: Engine) -> Engine:
    reset(test_db)
    return test_db


@pytest.fixture
def app(db: Engine, target: Target) -> FastAPI:
    from pydantic import PostgresDsn

    from app.bootstrap import create_app
    from app.core.settings.test import TestAppSettings

    return create_app(settings=TestAppSettings(db_url=PostgresDsn(target.async_url)))


@pytest_asyncio.fixture
async def initialized_app(app: FastAPI) -> AsyncGenerator[FastAPI]:
    async with LifespanManager(app):
        engine = app.state.pool.kw["bind"]  # engine created by the real startup handler
        engine.sync_engine.echo = False  # startup uses echo=True, which would print SQL parameters
        logging.getLogger("sqlalchemy.engine").setLevel(logging.WARNING)
        yield app
    await engine.dispose()  # the app's shutdown handler does not dispose the pool


@pytest_asyncio.fixture
async def client(initialized_app: FastAPI) -> AsyncGenerator[AsyncClient]:
    async with AsyncClient(
        transport=ASGITransport(initialized_app),
        base_url="http://test",
        headers={"Content-Type": "application/json"},
    ) as client:
        yield client
