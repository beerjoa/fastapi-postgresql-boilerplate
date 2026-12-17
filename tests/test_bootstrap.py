from datetime import UTC, datetime

import pytest
from httpx import ASGITransport, AsyncClient

from app.api.v1.router import _get_account_use_cases
from app.core.settings.dev import DevAppSettings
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
