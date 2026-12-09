"""ACC-03: legacy ``GET /auth/info`` contract beyond the shared authentication cases in ``test_users.py``.

These pins were recorded on the pre-move code and must stay green after it. They describe what the
legacy token reader accepts and rejects, not what a future strict principal contract will require.
Tokens are built from synthetic values only.
"""

from __future__ import annotations

import pytest
from jose import jwt

from tests.helpers import USER_A, bearer, signup
from tests.synthetic import LEGACY_EXP, SYNTHETIC_SECRET

pytestmark = pytest.mark.asyncio

INFO = "/api/v1/auth/info"
FAIL_AUTH_INVALID_TOKEN_PREFIX = "Invalid Token prefix."
FAIL_AUTH_VALIDATION_CREDENTIAL = "Couldn't validate credentials."
FAIL_VALIDATION_MATCHED_USER_EMAIL = "No user matched with email."


def _token(**claims) -> str:
    return jwt.encode(claims, SYNTHETIC_SECRET, algorithm="HS256")


def _identity(**overrides) -> dict:
    return {"id": 1, "username": "someone", "email": USER_A["email"], **overrides}


@pytest.mark.parametrize(
    "claims",
    [
        pytest.param({"exp": LEGACY_EXP}, id="no-sub"),
        pytest.param({"exp": LEGACY_EXP, "sub": "refresh"}, id="other-sub"),
        pytest.param({}, id="no-exp"),
        pytest.param({"exp": LEGACY_EXP, "id": 987654, "username": "stale_name"}, id="id-and-username-not-matched"),
        pytest.param({"exp": LEGACY_EXP, "id": "7"}, id="numeric-string-id"),
        pytest.param({"exp": str(LEGACY_EXP)}, id="numeric-string-exp"),
        pytest.param({"exp": LEGACY_EXP, "extra": "ignored"}, id="unknown-claim"),
    ],
)
async def test_legacy_reader_accepts_what_it_always_accepted_and_resolves_by_email_only(client, claims) -> None:
    created = await signup(client, USER_A)
    token = _token(**{**_identity(), **claims})

    response = await client.get(INFO, headers=bearer(token))

    assert response.status_code == 200
    assert (response.json()["data"]["id"], response.json()["data"]["email"]) == (created["id"], USER_A["email"])


@pytest.mark.parametrize(
    "claims",
    [
        pytest.param({"id": None}, id="id-null"),
        pytest.param({"id": "abc"}, id="id-not-numeric"),
        pytest.param({"username": 5}, id="username-not-text"),
        pytest.param({"email": 5}, id="email-not-text"),
        pytest.param({"email": None}, id="email-null"),
        pytest.param({"exp": "soon"}, id="exp-not-numeric"),
        pytest.param({"nbf": 4102444800}, id="not-yet-valid"),
        pytest.param({"aud": "someone"}, id="audience-without-expected-one"),
    ],
)
async def test_legacy_reader_rejects_malformed_claims_as_invalid_credentials(client, claims) -> None:
    await signup(client, USER_A)
    token = _token(**{**_identity(), "exp": LEGACY_EXP, **claims})

    response = await client.get(INFO, headers=bearer(token))

    assert (response.status_code, response.json()) == (403, {"detail": FAIL_AUTH_VALIDATION_CREDENTIAL})


@pytest.mark.parametrize("missing", ["id", "username", "email"])
async def test_legacy_reader_requires_each_identity_claim(client, missing) -> None:
    await signup(client, USER_A)
    claims = {k: v for k, v in _identity().items() if k != missing}

    response = await client.get(INFO, headers=bearer(_token(**claims, exp=LEGACY_EXP)))

    assert (response.status_code, response.json()) == (403, {"detail": FAIL_AUTH_VALIDATION_CREDENTIAL})


async def test_legacy_reader_rejects_a_missing_signature_and_other_algorithms(client) -> None:
    await signup(client, USER_A)
    signed = jwt.encode({**_identity(), "exp": LEGACY_EXP}, SYNTHETIC_SECRET, algorithm="HS256")
    unsigned = signed.rsplit(".", 1)[0]
    assert (await client.get(INFO, headers=bearer(unsigned))).status_code == 403
    hs512 = jwt.encode({**_identity(), "exp": LEGACY_EXP}, SYNTHETIC_SECRET, algorithm="HS512")
    response = await client.get(INFO, headers=bearer(hs512))
    assert (response.status_code, response.json()) == (403, {"detail": FAIL_AUTH_VALIDATION_CREDENTIAL})


async def test_header_shapes_beyond_the_shared_cases(client) -> None:
    await signup(client, USER_A)
    token = _token(**_identity(), exp=LEGACY_EXP)

    empty = await client.get(INFO, headers={"Authorization": ""})
    assert (empty.status_code, empty.json()) == (403, {"detail": "Not authenticated"})
    for value in (f"bearer  {token}", f"bearer {token} extra", f" bearer {token}", "bearer"):  # not exactly "<prefix> <token>"
        response = await client.get(INFO, headers={"Authorization": value})
        assert (response.status_code, response.json()) == (403, {"detail": FAIL_AUTH_INVALID_TOKEN_PREFIX}), value
    assert (await client.get(INFO, headers={"Authorization": f"bearer {token}"})).status_code == 200


async def test_email_must_match_an_active_row_exactly(client) -> None:
    created = await signup(client, USER_A)
    upper = _token(**_identity(email=USER_A["email"].upper()), exp=LEGACY_EXP)

    response = await client.get(INFO, headers=bearer(upper))

    assert (response.status_code, response.json()) == (400, {"detail": FAIL_VALIDATION_MATCHED_USER_EMAIL})
    assert created["id"]  # the real account exists; only the claim differs


async def test_success_body_is_public_fields_with_utc_timestamps_and_no_secrets(client) -> None:
    created = await signup(client, USER_A)

    body = (await client.get(INFO, headers=bearer(created["token"]))).json()

    assert body["message"] == "The user who matched with token."
    assert set(body["data"]) == {"id", "username", "email", "created_at", "updated_at", "deleted_at"}
    assert body["data"]["deleted_at"] is None and body["data"]["created_at"] is not None
