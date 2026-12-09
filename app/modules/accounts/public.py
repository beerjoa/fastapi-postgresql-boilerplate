from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class AuthenticatedPrincipal:
    """Who is calling, for other modules. Identity only: no profile, credential or token data."""

    account_id: int
