"""BASE-02: fixed synthetic legacy token/hash inputs that future (cross-version) tests can reuse.

Digests are pinned so the derivation stays reproducible; values are never printed or asserted in clear.
"""

from __future__ import annotations

import time

import bcrypt
import pytest
from jose import jwt
from sqlalchemy import event, text

from tests import synthetic as syn
from tests.helpers import USER_A, bearer, fetch_user_row, signup

API = "/api/v1"


def _insert_legacy_row(db) -> None:
    with db.begin() as conn:
        conn.execute(
            text("INSERT INTO public.users (id, username, email, salt, hashed_password) " "VALUES (:id, :u, :e, :s, :h)"),
            {"id": syn.LEGACY_USER_ID, "u": syn.LEGACY_USERNAME, "e": syn.LEGACY_EMAIL, "s": syn.LEGACY_SALT, "h": syn.build_legacy_hash()},
        )


def test_fixture_derivations_are_reproducible() -> None:
    assert syn.same_digest(syn.build_legacy_token(), syn.LEGACY_TOKEN_SHA256)
    assert syn.same_digest(syn.build_legacy_hash(), syn.LEGACY_HASH_SHA256)


@pytest.mark.asyncio
async def test_legacy_hash_signs_in_and_legacy_token_authenticates(client, db, initialized_app, monkeypatch) -> None:
    from app.modules.accounts.infrastructure import security

    _insert_legacy_row(db)
    app_engine = initialized_app.state.pool.kw["bind"].sync_engine
    commits = 0
    checked_out_during_verify: list[int] = []
    verify = security.verify_password

    def verify_without_checkout(plain: str, digest: str) -> bool:
        checked_out_during_verify.append(app_engine.pool.checkedout())
        return verify(plain, digest)

    monkeypatch.setattr(security, "verify_password", verify_without_checkout)

    def count_commit(_connection) -> None:
        nonlocal commits
        commits += 1

    event.listen(app_engine, "commit", count_commit)
    try:
        signin = await client.post(f"{API}/auth/signin", json={"email": syn.LEGACY_EMAIL, "password": syn.LEGACY_PASSWORD})
    finally:
        event.remove(app_engine, "commit", count_commit)
    assert commits == 0
    assert checked_out_during_verify == [0]
    assert app_engine.pool.checkedout() == 0
    assert signin.status_code == 200 and signin.json()["data"]["id"] == syn.LEGACY_USER_ID

    issued = signin.json()["data"]["token"]["access_token"]
    claims = jwt.decode(issued, syn.SYNTHETIC_SECRET, algorithms=["HS256"])
    assert set(claims) == {"id", "username", "email", "exp", "sub"}
    assert (claims["id"], claims["username"], claims["email"], claims["sub"]) == (syn.LEGACY_USER_ID, syn.LEGACY_USERNAME, syn.LEGACY_EMAIL, "access")
    assert 25 * 60 < claims["exp"] - time.time() <= 30 * 60 + 5
    principal = await initialized_app.state.account_use_cases.authenticate_principal(issued)
    assert principal.account_id == syn.LEGACY_USER_ID

    info = await client.get(f"{API}/auth/info", headers=bearer(syn.build_legacy_token()))
    assert info.status_code == 200
    assert (info.json()["data"]["id"], info.json()["data"]["email"]) == (syn.LEGACY_USER_ID, syn.LEGACY_EMAIL)
    patched = await client.patch(f"{API}/users", headers=bearer(issued), json={"username": "legacy_renamed"})
    assert patched.status_code == 200
    assert (patched.json()["data"]["id"], patched.json()["data"]["username"]) == (syn.LEGACY_USER_ID, "legacy_renamed")


@pytest.mark.asyncio
async def test_deleted_legacy_account_has_same_signin_response_as_missing_account(client, db) -> None:
    credentials = {"email": syn.LEGACY_EMAIL, "password": syn.LEGACY_PASSWORD}
    missing = await client.post(f"{API}/auth/signin", json=credentials)
    _insert_legacy_row(db)
    with db.begin() as connection:
        connection.execute(text("UPDATE users SET deleted_at = now() WHERE id = :id"), {"id": syn.LEGACY_USER_ID})

    deleted = await client.post(f"{API}/auth/signin", json=credentials)
    assert missing.status_code == deleted.status_code == 400
    assert (
        missing.json()
        == deleted.json()
        == {
            "app_exception": "Response4XX",
            "context": {"reason": "No user matched with email."},
        }
    )


@pytest.mark.asyncio
async def test_legacy_account_with_no_stored_digest_cannot_sign_in(client, db) -> None:
    _insert_legacy_row(db)
    with db.begin() as connection:
        connection.execute(text("UPDATE users SET hashed_password = NULL WHERE id = :id"), {"id": syn.LEGACY_USER_ID})

    response = await client.post(f"{API}/auth/signin", json={"email": syn.LEGACY_EMAIL, "password": syn.LEGACY_PASSWORD})
    assert response.status_code == 400
    assert response.json() == {"app_exception": "Response4XX", "context": {"reason": "Invalid user password."}}


@pytest.mark.asyncio
async def test_new_tokens_and_hashes_stay_readable_by_the_legacy_format(client, db) -> None:
    """Reverse direction: what the app issues now is verifiable with the documented legacy rules."""
    created = await signup(client, USER_A)
    claims = jwt.decode(created["token"], syn.SYNTHETIC_SECRET, algorithms=["HS256"])
    assert set(claims) == {"id", "username", "email", "exp", "sub"}
    assert (claims["id"], claims["username"], claims["email"], claims["sub"]) == (created["id"], USER_A["username"], USER_A["email"], "access")
    assert 25 * 60 < claims["exp"] - time.time() <= 30 * 60 + 5
    row = fetch_user_row(db, created["id"])
    assert row is not None
    uses_legacy_rounds = row["hashed_password"].startswith("$2b$12$")
    assert uses_legacy_rounds
    verifies_with_legacy_bcrypt = bcrypt.checkpw((row["salt"] + USER_A["password"]).encode(), row["hashed_password"].encode())
    assert verifies_with_legacy_bcrypt
