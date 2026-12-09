"""Preserve the separate v1 checks for the caller and the requested account."""

import pytest
from sqlalchemy import text

from tests.helpers import USER_A, USER_B, bearer, signup


@pytest.mark.asyncio
async def test_id_lookup_keeps_actor_and_target_states_separate(client, db) -> None:
    actor = await signup(client, USER_A)
    target = await signup(client, USER_B)
    with db.begin() as connection:
        updated_at = connection.execute(
            text("UPDATE users SET deleted_at = '2024-01-02 03:04:05+00' WHERE id = :id RETURNING updated_at"),
            {"id": target["id"]},
        ).scalar_one()

    response = await client.get(f"/api/v1/users/{target['id']}", headers=bearer(actor["token"]))
    assert response.status_code == 200
    assert response.json() == {
        "message": "The user who matched with ID.",
        "data": {
            "id": target["id"],
            "username": USER_B["username"],
            "email": USER_B["email"],
            "created_at": target["user"]["created_at"],
            "updated_at": updated_at.isoformat().replace("+00:00", "Z"),
            "deleted_at": "2024-01-02T03:04:05Z",
        },
    }

    rejected = await client.get(f"/api/v1/users/{actor['id']}", headers=bearer(target["token"]))
    assert rejected.status_code == 400
    assert rejected.json() == {"detail": "No user matched with email."}
