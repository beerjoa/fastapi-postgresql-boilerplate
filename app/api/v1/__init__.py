from fastapi import APIRouter, Request

from app.api.dependencies.auth_header import get_auth_token_from_header
from app.api.v1 import auth, users
from app.modules.accounts.application.use_cases import AccountUseCases
from app.modules.accounts.presentation.v1.auth import create_legacy_account_dependency
from app.modules.accounts.presentation.v1.auth import create_router as create_auth_router
from app.modules.accounts.presentation.v1.users import create_router as create_users_router


def _get_account_use_cases(request: Request) -> AccountUseCases:
    return request.app.state.account_use_cases


_current_account = create_legacy_account_dependency(_get_account_use_cases, get_auth_token_from_header)
api_router = APIRouter()
api_router.include_router(create_auth_router(_get_account_use_cases, _current_account), prefix="/auth", tags=["auth"])
api_router.include_router(auth.router, prefix="/auth", tags=["auth"])
api_router.include_router(create_users_router(_get_account_use_cases, _current_account), prefix="/users", tags=["users"])
api_router.include_router(users.router, prefix="/users", tags=["users"])
