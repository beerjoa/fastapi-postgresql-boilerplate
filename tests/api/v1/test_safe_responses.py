from datetime import datetime

import pytest
from httpx import AsyncClient
from sqlalchemy.exc import DatabaseError
from sqlalchemy.ext.asyncio import AsyncSession


@pytest.mark.asyncio
async def test_delete_only_returns_public_user_fields(client: AsyncClient):
    signup = await client.post(
        "/api/v1/auth/signup",
        json={"username": "delete-test", "email": "delete@example.invalid", "password": "synthetic-password"},
    )
    assert signup.status_code == 201
    account = signup.json()["data"]
    token = account["token"]["access_token"]

    response = await client.delete("/api/v1/users", headers={"Authorization": f"bearer {token}"})

    assert response.status_code == 200
    body = response.json()
    assert set(body) == {"message", "data"}
    assert body["message"] == "Deleted user successfully."
    data = body["data"]
    assert data["id"] == account["id"]
    assert data["username"] == account["username"]
    assert data["email"] == account["email"]
    assert datetime.fromisoformat(data["created_at"]) == datetime.fromisoformat(account["created_at"])
    for field in ("created_at", "updated_at", "deleted_at"):
        assert data[field] == datetime.fromisoformat(data[field]).isoformat()
    assert set(data) == {"id", "username", "email", "created_at", "updated_at", "deleted_at"}


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("method", "path", "request_args"),
    [
        pytest.param("GET", "/api/v1/users", {}, id="list"),
        pytest.param("POST", "/api/v1/auth/signin", {"json": {"email": "sample@example.test", "password": "sample"}}, id="signin"),
    ],
)
async def test_database_error_retains_500_envelope_without_driver_details(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch, method: str, path: str, request_args: dict
):
    async def fail_execute(_session, _statement):
        error = RuntimeError("synthetic driver error")
        error.__context__ = RuntimeError("synthetic driver context")
        raise DatabaseError("synthetic statement", {"value": "synthetic argument"}, error, code="synthetic-code")

    monkeypatch.setattr(AsyncSession, "execute", fail_execute)

    response = await client.request(method, path, **request_args)

    assert response.status_code == 500
    assert response.json() == {
        "app_exception": "AppExceptionCase",
        "context": {"reason": "Database error", "code": "database_error"},
    }
