"""Existing API scenarios with independent PostgreSQL fixtures."""

from __future__ import annotations

import pytest
from sqlalchemy import text

from tests.helpers import USER_A, USER_B, bearer, count_users, fetch_user_row, signup

pytestmark = pytest.mark.asyncio

PUBLIC_FIELDS = {"id", "username", "email", "created_at", "updated_at", "deleted_at"}
API = "/api/v1"
# Expected messages are literals captured on the baseline, so a production wording change fails here.
FAIL_VALIDATION_MATCHED_USER_EMAIL = "No user matched with email."
FAIL_VALIDATION_MATCHED_USER_ID = "No user matched with ID."
FAIL_VALIDATION_USER_DUPLICATED = "There is a duplicate user already."
FAIL_VALIDATION_USER_WRONG_PASSWORD = "Invalid user password."
SUCCESS_DELETE_USER = "Deleted user successfully."
SUCCESS_GET_USERS = "Filtered users."
SUCCESS_MATCHED_USER_ID = "The user who matched with ID."
SUCCESS_MATCHED_USER_TOKEN = "The user who matched with token."
SUCCESS_SIGN_IN = "Signed in successfully."
SUCCESS_SIGN_UP = "Signed up successfully."
SUCCESS_UPDATE_USER = "Updated user data successfully."


def _assert_app_exception(response, status: int, reason: str) -> None:
    body = response.json()
    assert response.status_code == status
    assert set(body) == {"app_exception", "context"}
    assert body["app_exception"] == "Response4XX"
    assert body["context"] == {"reason": reason}



async def test_signup_201_body_and_persisted_row(client, db) -> None:
    response = await client.post(f"{API}/auth/signup", json=USER_A)
    body = response.json()
    assert response.status_code == 201
    assert set(body) == {"message", "data"}
    assert body["message"] == SUCCESS_SIGN_UP
    data = body["data"]
    assert set(data) == PUBLIC_FIELDS | {"token"}
    assert (data["username"], data["email"], data["deleted_at"]) == (USER_A["username"], USER_A["email"], None)
    assert data["created_at"] is not None
    assert set(data["token"]) == {"access_token", "token_type"}
    assert data["token"]["token_type"] == "bearer"
    row = fetch_user_row(db, data["id"])
    assert (row["username"], row["email"], row["deleted_at"]) == (USER_A["username"], USER_A["email"], None)
    stored_as_hash = row["hashed_password"] and row["hashed_password"] != USER_A["password"]  # stored hashed, never plain
    assert stored_as_hash


@pytest.mark.parametrize("field", ["username", "email"])
async def test_signup_duplicate_active_identifier_400(client, field) -> None:
    await signup(client, USER_A)
    other = {**USER_B, field: USER_A[field]}
    _assert_app_exception(await client.post(f"{API}/auth/signup", json=other), 400, FAIL_VALIDATION_USER_DUPLICATED)


async def test_signin_200_token_and_body(client) -> None:
    created = await signup(client, USER_A)
    response = await client.post(f"{API}/auth/signin", json={"email": USER_A["email"], "password": USER_A["password"]})
    body = response.json()
    assert response.status_code == 200
    assert (set(body), body["message"]) == ({"message", "data"}, SUCCESS_SIGN_IN)
    assert set(body["data"]) == PUBLIC_FIELDS | {"token"}
    assert body["data"]["id"] == created["id"]
    assert body["data"]["token"]["token_type"] == "bearer"
    has_token = bool(body["data"]["token"]["access_token"])
    assert has_token


async def test_signin_unknown_email_400(client) -> None:
    response = await client.post(f"{API}/auth/signin", json={"email": "nobody@example.test", "password": "x"})
    _assert_app_exception(response, 400, FAIL_VALIDATION_MATCHED_USER_EMAIL)


async def test_signin_wrong_password_400(client) -> None:
    await signup(client, USER_A)
    response = await client.post(f"{API}/auth/signin", json={"email": USER_A["email"], "password": "wrong-synthetic"})
    _assert_app_exception(response, 400, FAIL_VALIDATION_USER_WRONG_PASSWORD)


async def test_auth_info_200_returns_own_account(client) -> None:
    created = await signup(client, USER_A)
    response = await client.get(f"{API}/auth/info", headers=bearer(created["token"]))
    body = response.json()
    assert response.status_code == 200
    assert (set(body), body["message"]) == ({"message", "data"}, SUCCESS_MATCHED_USER_TOKEN)
    assert set(body["data"]) == PUBLIC_FIELDS  # no token, no credential fields
    assert (body["data"]["id"], body["data"]["email"]) == (created["id"], USER_A["email"])


async def test_users_all_200_lists_public_fields_including_deleted_rows(client) -> None:
    a = await signup(client, USER_A)
    b = await signup(client, USER_B)
    assert (await client.delete(f"{API}/users", headers=bearer(b["token"]))).status_code == 200

    response = await client.get(f"{API}/users")  # no Authorization header
    body = response.json()
    assert response.status_code == 200
    assert (set(body), body["message"]) == ({"message", "data"}, SUCCESS_GET_USERS)
    by_id = {u["id"]: u for u in body["data"]}  # order is not guaranteed, so compare by id
    assert set(by_id) == {a["id"], b["id"]}
    assert all(set(u) == PUBLIC_FIELDS for u in by_id.values())
    assert by_id[a["id"]]["deleted_at"] is None
    assert by_id[b["id"]]["deleted_at"] is not None


async def test_user_by_id_200_other_account_and_deleted_account(client) -> None:
    """Current contract: any authenticated caller reads any row, deleted rows included."""
    a = await signup(client, USER_A)
    b = await signup(client, USER_B)
    other = await client.get(f"{API}/users/{b['id']}", headers=bearer(a["token"]))
    assert other.status_code == 200
    assert (set(other.json()), other.json()["message"]) == ({"message", "data"}, SUCCESS_MATCHED_USER_ID)
    assert set(other.json()["data"]) == PUBLIC_FIELDS
    assert other.json()["data"]["email"] == USER_B["email"]

    await client.delete(f"{API}/users", headers=bearer(b["token"]))
    deleted = await client.get(f"{API}/users/{b['id']}", headers=bearer(a["token"]))
    assert deleted.status_code == 200
    assert deleted.json()["data"]["deleted_at"] is not None


async def test_user_by_id_missing_404_and_non_integer_422(client) -> None:
    a = await signup(client, USER_A)
    _assert_app_exception(await client.get(f"{API}/users/999999", headers=bearer(a["token"])), 404, FAIL_VALIDATION_MATCHED_USER_ID)
    response = await client.get(f"{API}/users/abc", headers=bearer(a["token"]))
    assert response.status_code == 422
    assert [(e["type"], tuple(e["loc"])) for e in response.json()["detail"]] == [("int_parsing", ("path", "user_id"))]


async def test_patch_renames_and_the_new_value_is_persisted_and_readable(client, db) -> None:
    a = await signup(client, USER_A)
    new_name = "renamed_synthetic"
    assert new_name != USER_A["username"]  # the request must carry a different value than the stored one

    response = await client.patch(f"{API}/users", json={"username": new_name}, headers=bearer(a["token"]))
    body = response.json()
    assert response.status_code == 200
    assert (set(body), body["message"]) == ({"message", "data"}, SUCCESS_UPDATE_USER)
    assert set(body["data"]) == PUBLIC_FIELDS
    assert (body["data"]["id"], body["data"]["username"], body["data"]["email"]) == (a["id"], new_name, USER_A["email"])

    row = fetch_user_row(db, a["id"])  # persisted
    assert (row["username"], row["email"]) == (new_name, USER_A["email"])
    reread = await client.get(f"{API}/users/{a['id']}", headers=bearer(a["token"]))  # re-read through the API
    assert reread.json()["data"]["username"] == new_name


async def test_delete_soft_deletes_the_caller_and_blocks_the_old_credentials(client, db) -> None:
    a = await signup(client, USER_A)
    b = await signup(client, USER_B)

    response = await client.delete(f"{API}/users", headers=bearer(a["token"]))
    body = response.json()
    assert response.status_code == 200
    assert (set(body), body["message"]) == ({"message", "data"}, SUCCESS_DELETE_USER)
    data = body["data"]
    assert PUBLIC_FIELDS <= set(data)  # public fields are the contract; nothing else is pinned here
    assert (data["id"], data["username"], data["email"]) == (a["id"], USER_A["username"], USER_A["email"])
    assert data["deleted_at"] is not None

    row = fetch_user_row(db, a["id"])  # soft delete: the row remains
    assert row is not None and row["deleted_at"] is not None and count_users(db) == 2
    assert fetch_user_row(db, b["id"])["deleted_at"] is None

    # the deleted account can no longer authenticate or sign in; its e-mail is "unmatched"
    info = await client.get(f"{API}/auth/info", headers=bearer(a["token"]))
    assert (info.status_code, info.json()) == (400, {"detail": FAIL_VALIDATION_MATCHED_USER_EMAIL})
    signin = await client.post(f"{API}/auth/signin", json={"email": USER_A["email"], "password": USER_A["password"]})
    _assert_app_exception(signin, 400, FAIL_VALIDATION_MATCHED_USER_EMAIL)
    # but the row stays visible in the list and by id
    listed = {u["id"]: u for u in (await client.get(f"{API}/users")).json()["data"]}
    assert listed[a["id"]]["deleted_at"] is not None
    with db.begin() as conn:
        assert conn.execute(text("SELECT count(*) FROM public.users WHERE deleted_at IS NOT NULL")).scalar_one() == 1
