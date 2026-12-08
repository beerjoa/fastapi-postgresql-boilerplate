"""BASE-02: fixed synthetic legacy token/hash inputs that future (cross-version) tests can reuse.

Digests are pinned so the derivation stays reproducible; values are never printed or asserted in clear.
"""

from __future__ import annotations

import time

import bcrypt
import pytest
from jose import jwt
from sqlalchemy import text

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
async def test_legacy_hash_signs_in_and_legacy_token_authenticates(client, db) -> None:
    _insert_legacy_row(db)
    signin = await client.post(f"{API}/auth/signin", json={"email": syn.LEGACY_EMAIL, "password": syn.LEGACY_PASSWORD})
    assert signin.status_code == 200 and signin.json()["data"]["id"] == syn.LEGACY_USER_ID
    info = await client.get(f"{API}/auth/info", headers=bearer(syn.build_legacy_token()))
    assert info.status_code == 200
    assert (info.json()["data"]["id"], info.json()["data"]["email"]) == (syn.LEGACY_USER_ID, syn.LEGACY_EMAIL)


@pytest.mark.asyncio
async def test_new_tokens_and_hashes_stay_readable_by_the_legacy_format(client, db) -> None:
    """Reverse direction: what the app issues now is verifiable with the documented legacy rules."""
    created = await signup(client, USER_A)
    claims = jwt.decode(created["token"], syn.SYNTHETIC_SECRET, algorithms=["HS256"])
    assert set(claims) == {"id", "username", "email", "exp", "sub"}
    assert (claims["id"], claims["username"], claims["email"], claims["sub"]) == (created["id"], USER_A["username"], USER_A["email"], "access")
    assert 25 * 60 < claims["exp"] - time.time() <= 30 * 60 + 5
    row = fetch_user_row(db, created["id"])
    uses_legacy_rounds = row["hashed_password"].startswith("$2b$12$")
    assert uses_legacy_rounds
    verifies_with_legacy_bcrypt = bcrypt.checkpw((row["salt"] + USER_A["password"]).encode(), row["hashed_password"].encode())
    assert verifies_with_legacy_bcrypt
