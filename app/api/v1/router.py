from fastapi import APIRouter, Depends, Request
from fastapi.exceptions import HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from starlette.status import HTTP_401_UNAUTHORIZED, HTTP_500_INTERNAL_SERVER_ERROR

from app.core.settings.app import AppSettings
from app.modules.accounts.application.ports import AccountReadError, ActiveAccountNotFound, InvalidCredentials
from app.modules.accounts.application.use_cases import AccountUseCases
from app.modules.accounts.presentation.v1.auth import create_account_dependency
from app.modules.accounts.presentation.v1.auth import create_router as create_auth_router
from app.modules.accounts.presentation.v1.auth_header import create_auth_token_dependency
from app.modules.accounts.presentation.v1.users import create_router as create_users_router
from app.modules.todos.application.use_cases import TodoUseCases
from app.modules.todos.presentation.v1.router import create_router as create_todos_router

_todos_bearer = HTTPBearer(auto_error=False)


def _get_account_use_cases(request: Request) -> AccountUseCases:
    return request.app.state.account_use_cases


def _get_todo_use_cases(request: Request) -> TodoUseCases:
    return request.app.state.todo_use_cases


async def _current_todo_owner_id(
    credentials: HTTPAuthorizationCredentials | None = Depends(_todos_bearer),
    accounts: AccountUseCases = Depends(_get_account_use_cases),
) -> int:
    if credentials is not None:
        try:
            principal = await accounts.authenticate_principal(credentials.credentials)
            return principal.account_id
        except (InvalidCredentials, ActiveAccountNotFound):
            pass
        except AccountReadError as error:
            raise HTTPException(status_code=HTTP_500_INTERNAL_SERVER_ERROR, detail=error.reason) from None
    raise HTTPException(status_code=HTTP_401_UNAUTHORIZED, detail=InvalidCredentials.reason, headers={"WWW-Authenticate": "Bearer"})


def create_api_router(settings: AppSettings) -> APIRouter:
    get_token = create_auth_token_dependency(settings.auth_header_key, settings.jwt_token_prefix)
    current_account = create_account_dependency(_get_account_use_cases, get_token, lambda accounts, token: accounts.resolve_legacy_account(token))
    current_account_writer = create_account_dependency(_get_account_use_cases, get_token, lambda accounts, token: accounts.authenticate_account_write(token))

    router = APIRouter()
    router.include_router(create_auth_router(_get_account_use_cases, current_account), prefix="/auth", tags=["auth"])
    router.include_router(create_users_router(_get_account_use_cases, current_account, current_account_writer), prefix="/users", tags=["users"])
    router.include_router(create_todos_router(_get_todo_use_cases, _current_todo_owner_id), prefix="/todos", tags=["todos"])
    return router
