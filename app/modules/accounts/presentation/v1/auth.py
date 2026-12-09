from collections.abc import Callable

from fastapi import APIRouter, Depends, Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import HTTPException
from fastapi.responses import JSONResponse
from starlette.status import HTTP_200_OK, HTTP_400_BAD_REQUEST, HTTP_403_FORBIDDEN, HTTP_500_INTERNAL_SERVER_ERROR

from app.core import constant
from app.modules.accounts.application.dto import AccountView
from app.modules.accounts.application.ports import AccountReadError, ActiveAccountNotFound, InvalidCredentials
from app.modules.accounts.application.use_cases import AccountUseCases
from app.schemas.user import UserOutData, UserResponse
from app.utils.app_exceptions import ERROR_RESPONSES, AppExceptionCase


def create_legacy_account_dependency(
    get_accounts: Callable[[Request], AccountUseCases],
    get_token: Callable[..., str],
) -> Callable[..., object]:
    """Dependency for routes that authenticate like legacy ``GET /auth/info``; the one place that maps auth errors to HTTP."""

    async def current_account(
        token: str = Depends(get_token),
        accounts: AccountUseCases = Depends(get_accounts),
    ) -> AccountView:
        try:
            return await accounts.resolve_legacy_account(token)
        except InvalidCredentials:
            raise HTTPException(status_code=HTTP_403_FORBIDDEN, detail=constant.FAIL_AUTH_VALIDATION_CREDENTIAL) from None
        except ActiveAccountNotFound:
            raise HTTPException(status_code=HTTP_400_BAD_REQUEST, detail=constant.FAIL_VALIDATION_MATCHED_USER_EMAIL) from None
        except AccountReadError as error:
            raise AppExceptionCase(
                status_code=HTTP_500_INTERNAL_SERVER_ERROR,
                context={"reason": error.reason, "code": error.code},
            ) from None

    return current_account


def create_router(get_accounts: Callable[[Request], AccountUseCases], get_token: Callable[..., str]) -> APIRouter:
    router = APIRouter()
    current_account = create_legacy_account_dependency(get_accounts, get_token)

    @router.get(
        path="/info",
        status_code=HTTP_200_OK,
        response_model=UserResponse,
        responses=ERROR_RESPONSES,
        name="auth:info",
    )
    async def get_user_by_token(
        *,
        account: AccountView = Depends(current_account),
    ) -> JSONResponse:
        """
        Create new users.
        """
        return JSONResponse(
            content={"message": constant.SUCCESS_MATCHED_USER_TOKEN, "data": jsonable_encoder(UserOutData.model_validate(account))},
        )

    return router
