from datetime import UTC, datetime

import pytest
from asgi_lifespan import LifespanManager
from httpx import ASGITransport, AsyncClient
from pydantic import PostgresDsn, SecretStr
from sqlalchemy import event
from sqlalchemy.ext.asyncio import create_async_engine

from app.api.v1.router import _get_account_use_cases
from app.core import events
from app.core.settings.dev import DevAppSettings
from app.database import events as database_events
from app.modules.accounts.application.dto import AccountView


@pytest.mark.asyncio
async def test_each_app_uses_its_own_accounts_header_and_prefix():
    from app.bootstrap import create_app

    class Accounts:
        async def resolve_legacy_account(self, token):
            assert token == "synthetic-token"
            return AccountView(1, "example", "example@example.com", datetime(2025, 1, 1, tzinfo=UTC), None, None)

    one = create_app(settings=DevAppSettings(auth_header_key="X-First", jwt_token_prefix="first"))
    two = create_app(settings=DevAppSettings(auth_header_key="X-Second", jwt_token_prefix="second"))
    for application, header, prefix, other_header, other_prefix in (
        (one, "X-First", "first", "X-Second", "second"),
        (two, "X-Second", "second", "X-First", "first"),
    ):
        application.dependency_overrides[_get_account_use_cases] = Accounts
        security = application.openapi()["components"]["securitySchemes"]
        assert security["RWAPIKeyHeader"] == {"type": "apiKey", "in": "header", "name": header}

        async with AsyncClient(transport=ASGITransport(application), base_url="http://test") as client:
            path = "/api/v1/auth/info"
            valid = await client.get(path, headers={header: f"{prefix} synthetic-token"})
            wrong_header = await client.get(path, headers={other_header: f"{prefix} synthetic-token"})
            wrong_prefix = await client.get(path, headers={header: f"{other_prefix} synthetic-token"})

        assert valid.status_code == 200
        assert valid.json()["data"]["id"] == 1
        assert wrong_header.status_code == 403
        assert wrong_prefix.status_code == 403


@pytest.mark.asyncio
@pytest.mark.parametrize("use_default", [False, True], ids=["explicit-settings", "cached-default"])
async def test_running_apps_snapshot_shared_settings_and_own_distinct_engines(monkeypatch, use_default):
    from app import bootstrap

    disposed = []
    original_create = database_events.create_async_engine
    original_build = events.build_account_use_cases
    signing_keys = []

    def observe_engine(**kwargs):
        engine = original_create(**kwargs)
        event.listen(engine.sync_engine, "engine_disposed", disposed.append)
        return engine

    def observe_signing_key(factory, secret_key):
        signing_keys.append(secret_key)
        return original_build(factory, secret_key)

    monkeypatch.setattr(database_events, "create_async_engine", observe_engine)
    monkeypatch.setattr(events, "build_account_use_cases", observe_signing_key)
    settings = DevAppSettings(
        db_url=PostgresDsn("postgresql+asyncpg://localhost/first"),
        secret_key=SecretStr("synthetic-first-secret"),
    )
    if use_default:
        monkeypatch.setattr(bootstrap, "get_app_settings", lambda: settings)
    factory_settings = None if use_default else settings
    one = bootstrap.create_app(factory_settings)
    settings.db_url = PostgresDsn("postgresql+asyncpg://localhost/second")
    settings.secret_key = SecretStr("synthetic-second-secret")
    two = bootstrap.create_app(factory_settings)

    async with LifespanManager(one):
        async with LifespanManager(two):
            assert one.state.engine is not two.state.engine
            assert one.state.engine.url.database == "first"
            assert two.state.engine.url.database == "second"
            assert one.state.account_use_cases is not two.state.account_use_cases
            assert one.state.todo_use_cases is not two.state.todo_use_cases
            assert signing_keys == ["synthetic-first-secret", "synthetic-second-secret"]
            assert not disposed
        assert disposed == [two.state.engine.sync_engine]
    assert disposed == [two.state.engine.sync_engine, one.state.engine.sync_engine]


@pytest.mark.asyncio
async def test_engine_is_disposed_when_use_case_assembly_fails(monkeypatch):
    from app.bootstrap import create_app

    settings = DevAppSettings()
    engine = create_async_engine(str(settings.db_url))
    disposed = []
    event.listen(engine.sync_engine, "engine_disposed", disposed.append)
    failure = RuntimeError("synthetic assembly failure")

    def fail_assembly(*args):
        raise failure

    monkeypatch.setattr(database_events, "create_async_engine", lambda **kwargs: engine)
    monkeypatch.setattr(events, "build_todo_use_cases", fail_assembly)
    with pytest.raises(RuntimeError) as raised:
        async with LifespanManager(create_app(settings=settings)):
            pytest.fail("startup should not complete")

    assert raised.value is failure
    assert disposed == [engine.sync_engine]
