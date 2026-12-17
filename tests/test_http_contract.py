from datetime import UTC, datetime

import pytest
from httpx import ASGITransport, AsyncClient

from app.api.v1.router import _get_account_use_cases
from app.bootstrap import create_app
from app.modules.accounts.application.dto import AccountView

pytestmark = pytest.mark.asyncio


async def test_accounts_list_preserves_public_dates_and_nulls():
    class Accounts:
        async def list_accounts(self, _query):
            return [AccountView(1, "example", "example@example.com", datetime(2025, 1, 1, tzinfo=UTC), None, None)]

    application = create_app()
    application.dependency_overrides[_get_account_use_cases] = Accounts
    async with AsyncClient(transport=ASGITransport(application), base_url="http://test") as client:
        response = await client.get("/api/v1/users")

    assert response.status_code == 200
    assert response.json() == {
        "message": "Filtered users.",
        "data": [
            {
                "id": 1,
                "username": "example",
                "email": "example@example.com",
                "created_at": "2025-01-01T00:00:00Z",
                "updated_at": None,
                "deleted_at": None,
            }
        ],
    }


async def test_unsupported_method_preserves_allow():
    application = create_app()
    async with AsyncClient(transport=ASGITransport(application), base_url="http://test") as client:
        response = await client.put("/api/v1/users")

    assert response.status_code == 405
    assert "GET" in response.headers["Allow"]
    assert response.json() == {"detail": "Method Not Allowed"}


@pytest.mark.parametrize(
    ("body", "location"),
    [
        ('{"email":"person@example.com","password":{"value":"synthetic-rejected-value"}}', ["body", "password"]),
        ('{"password":"synthetic-rejected-value",}', None),
    ],
    ids=["invalid-field", "malformed-json"],
)
async def test_accounts_validation_never_echoes_rejected_input(body, location):
    application = create_app()
    application.dependency_overrides[_get_account_use_cases] = object
    async with AsyncClient(transport=ASGITransport(application), base_url="http://test") as client:
        response = await client.post("/api/v1/auth/signin", content=body, headers={"Content-Type": "application/json"})

    assert response.status_code == 422
    [error] = response.json()["detail"]
    assert set(error) == {"type", "loc", "msg"}
    if location is None:
        assert error["loc"][0] == "body"
    else:
        assert error["loc"] == location
    assert "synthetic-rejected-value" not in response.text


async def test_todo_authentication_error_keeps_bearer_challenge():
    application = create_app()
    application.dependency_overrides[_get_account_use_cases] = object
    async with AsyncClient(transport=ASGITransport(application), base_url="http://test") as client:
        response = await client.get("/api/v1/todos")

    assert response.status_code == 401
    assert response.headers["WWW-Authenticate"] == "Bearer"
