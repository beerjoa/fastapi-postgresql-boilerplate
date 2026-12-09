from collections.abc import Callable
from datetime import UTC, datetime

from jose import JWTError, jwt
from pydantic import BaseModel, ValidationError

from app.modules.accounts.application.dto import TokenClaims
from app.modules.accounts.application.ports import InvalidCredentials

# Same values as ``app.core.token``; that module cannot be imported from here (it pulls in legacy schemas/models).
ALGORITHM = "HS256"
JWT_SUBJECT = "access"
ACCESS_TOKEN_EXPIRE_SECONDS = 30 * 60


class _IdentityClaims(BaseModel):
    """Equivalent of the legacy ``TokenUser``: the identity claims every token must carry."""

    id: int
    username: str
    email: str


def _utc_now_seconds() -> int:
    return int(datetime.now(UTC).timestamp())


class JoseTokenService:
    """Reads tokens with python-jose. The key (and, for tests, the clock) is injected; this class never reads settings."""

    def __init__(self, secret_key: str, now: Callable[[], int] = _utc_now_seconds) -> None:
        self._secret_key = secret_key
        self._now = now

    def issue(self, *, account_id: int, username: str, email: str) -> str:
        claims = {"id": account_id, "username": username, "email": email, "sub": JWT_SUBJECT, "exp": self._now() + ACCESS_TOKEN_EXPIRE_SECONDS}
        return jwt.encode(claims, self._secret_key, algorithm=ALGORITHM)

    def decode_legacy(self, token: str) -> TokenClaims:
        """Same rules as ``app.core.token.get_user_from_token``: ``exp`` optional, ``sub`` ignored, claims coerced.

        A non-numeric-typed ``exp`` such as ``null`` raises ``TypeError`` inside python-jose; that is left uncaught
        exactly as the legacy reader leaves it.
        """
        try:
            claims = _IdentityClaims(**jwt.decode(token, self._secret_key, algorithms=ALGORITHM))
        except (JWTError, ValidationError):
            pass
        else:
            return TokenClaims(account_id=claims.id, email=claims.email)
        raise InvalidCredentials()  # outside ``except`` so no library error (token text, claims) is chained

    def decode_strict(self, token: str) -> TokenClaims:
        """Signature, required unexpired integer ``exp``, ``sub`` equal to the access purpose, exactly typed claims."""
        try:
            decoded = jwt.decode(
                token,
                self._secret_key,
                algorithms=ALGORITHM,
                subject=JWT_SUBJECT,
                options={"require_exp": True, "require_sub": True},
            )
            claims = _IdentityClaims.model_validate(decoded, strict=True)
        except (JWTError, ValidationError, TypeError):  # TypeError: python-jose on a null or list ``exp``
            pass
        else:
            exp = decoded["exp"]
            # python-jose accepts numeric strings and floats, and only rejects ``exp < now``: the exact
            # expiry second would still pass. "Unexpired" means strictly after now.
            if isinstance(exp, int) and not isinstance(exp, bool) and exp > self._now():
                return TokenClaims(account_id=claims.id, email=claims.email)
        raise InvalidCredentials()
