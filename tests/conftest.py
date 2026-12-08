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
from sqlalchemy.engine import Engine, make_url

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


@pytest.fixture(scope="session")
def _app_logs_in_tmp(test_db: Engine, tmp_path_factory) -> Iterator[None]:
    """The app logger writes to /var/logs/app; redirect only that file sink to a tmp dir."""
    from app.utils.custom_logging import CustomizeLogger

    log_dir = str(tmp_path_factory.mktemp("app-logs"))
    original = CustomizeLogger.load_logging_config.__func__

    def load_with_tmp_path(cls, config_path):
        config = original(cls, config_path)
        config["logger"]["path"] = log_dir
        return config

    monkeypatch = pytest.MonkeyPatch()
    monkeypatch.setattr(CustomizeLogger, "load_logging_config", classmethod(load_with_tmp_path))
    try:
        yield
    finally:
        monkeypatch.undo()


@pytest.fixture
def db(test_db: Engine) -> Engine:
    reset(test_db)
    return test_db


@pytest.fixture
def app(db: Engine, target: Target, _app_logs_in_tmp: None) -> FastAPI:
    from loguru import logger

    from app.core import settings
    from app.main import create_app  # first import must happen after the guard and logger redirect

    # The settings must point at the validated target, not at a default.
    configured = make_url(str(settings.db_url))
    assert (configured.host, configured.port, configured.database) == (
        make_url(target.async_url).host,
        target.port,
        target.name,
    ), "app settings do not point at the approved test database"
    application = create_app()
    logger.remove()  # no sinks: request/DB logs can carry synthetic hashes and tokens
    return application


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
