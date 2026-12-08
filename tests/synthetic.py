"""Fixed synthetic inputs for legacy token/hash fixtures (no real credentials).

Everything is derived deterministically from the constants below, so future
cross-version tests (legacy code reading new data and the reverse) can rebuild
byte-identical fixtures. Values are never printed; drift is detected through
SHA-256 pins compared as booleans.

Legacy formats (as written by the current app):

* access token: HS256 JWT, claims ``id``, ``username``, ``email``, ``exp``, ``sub="access"``
* stored password: ``users.salt`` = bcrypt salt string, ``users.hashed_password`` =
  bcrypt hash of ``salt + password`` (``$2b$12$...``)
"""

from __future__ import annotations

import hashlib
import hmac

import bcrypt
from jose import jwt

SYNTHETIC_SECRET = "secret-test"  # app.core.settings.test default; only valid for APP_ENV=test
LEGACY_USER_ID = 4242
LEGACY_USERNAME = "legacy_user"
LEGACY_EMAIL = "legacy.user@example.test"
LEGACY_PASSWORD = "legacy-synthetic-password-1"
LEGACY_EXP = 4102444800  # 2100-01-01T00:00:00Z, keeps the token reproducible and unexpired
LEGACY_SALT = "$2b$12$AAAAAAAAAAAAAAAAAAAAAu"  # value stored in users.salt
_LEGACY_BCRYPT_SALT = b"$2b$12$abcdefghijklmnopqrstuu"  # makes the hash deterministic

# SHA-256 of the derived values; compare with `same_digest`, never print.
LEGACY_TOKEN_SHA256 = "c0526001307837363120164d6e0ed9508ec433ce8a8b8beb9e94640b6e28db99"
LEGACY_HASH_SHA256 = "25deb4a42e38752855dca570aa2459cb1f703685bd3298285e6c472efeba7fe6"


def build_legacy_token(
    secret: str = SYNTHETIC_SECRET,
    *,
    user_id: int = LEGACY_USER_ID,
    username: str = LEGACY_USERNAME,
    email: str = LEGACY_EMAIL,
    exp: int = LEGACY_EXP,
    sub: str = "access",
) -> str:
    return jwt.encode({"id": user_id, "username": username, "email": email, "exp": exp, "sub": sub}, secret, algorithm="HS256")


def build_legacy_hash(password: str = LEGACY_PASSWORD, salt: str = LEGACY_SALT) -> str:
    return bcrypt.hashpw((salt + password).encode(), _LEGACY_BCRYPT_SALT).decode()


def same_digest(value: str, pinned_sha256: str) -> bool:
    return hmac.compare_digest(hashlib.sha256(value.encode()).hexdigest(), pinned_sha256)
