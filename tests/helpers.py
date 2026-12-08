"""Small helpers shared by the API baseline tests. Credentials are synthetic."""

from __future__ import annotations

from typing import Any

from httpx import AsyncClient
from sqlalchemy import text
from sqlalchemy.engine import Engine

USER_A = {"username": "alice_synthetic", "email": "alice@example.test", "password": "alice-synthetic-pw"}
USER_B = {"username": "bob_synthetic", "email": "bob@example.test", "password": "bob-synthetic-pw"}


def bearer(access_token: str, prefix: str = "bearer") -> dict[str, str]:
    return {"Authorization": f"{prefix} {access_token}"}


async def signup(client: AsyncClient, user: dict[str, str]) -> dict[str, Any]:
    """Sign up through the API; returns {'id', 'token', 'user': <data>}. Asserts 201."""
    response = await client.post("/api/v1/auth/signup", json=user)
    assert response.status_code == 201
    data = response.json()["data"]
    return {"id": data["id"], "token": data["token"]["access_token"], "user": data}


def fetch_user_row(db: Engine, user_id: int) -> dict[str, Any] | None:
    """Read the persisted row directly. Credential columns are reduced to non-secret facts."""
    with db.connect() as conn:
        row = conn.execute(
            text("SELECT id, username, email, deleted_at, salt, hashed_password FROM users WHERE id = :id"),
            {"id": user_id},
        ).one_or_none()
    if row is None:
        return None
    return {
        "id": row.id,
        "username": row.username,
        "email": row.email,
        "deleted_at": row.deleted_at,
        "salt": row.salt,
        "hashed_password": row.hashed_password,
    }


def count_users(db: Engine) -> int:
    with db.connect() as conn:
        return conn.execute(text("SELECT count(*) FROM users")).scalar_one()
