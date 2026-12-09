from collections.abc import Callable

from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.accounts.application.use_cases import AccountUseCases
from app.modules.accounts.infrastructure.passwords import LegacyPasswordHasher
from app.modules.accounts.infrastructure.persistence import SqlAlchemyAccountUnitOfWork
from app.modules.accounts.infrastructure.tokens import JoseTokenService


def build_account_use_cases(session_factory: Callable[[], AsyncSession], secret_key: str) -> AccountUseCases:
    """Assemble the accounts use cases on the existing session factory (``app.state.pool``) and signing key.

    Each call opens its own unit of work and session; nothing stateful is shared.
    """
    return AccountUseCases(lambda: SqlAlchemyAccountUnitOfWork(session_factory), JoseTokenService(secret_key), LegacyPasswordHasher())
