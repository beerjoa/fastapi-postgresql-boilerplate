from fastapi import APIRouter, Request

from app.api.v1 import auth, users
from app.modules.accounts.application.use_cases import AccountUseCases
from app.modules.accounts.presentation.v1.users import create_router


def _get_account_use_cases(request: Request) -> AccountUseCases:
    return request.app.state.account_use_cases


api_router = APIRouter()
api_router.include_router(auth.router, prefix="/auth", tags=["auth"])
api_router.include_router(create_router(_get_account_use_cases), prefix="/users", tags=["users"])
api_router.include_router(users.router, prefix="/users", tags=["users"])
