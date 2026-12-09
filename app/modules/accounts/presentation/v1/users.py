from collections.abc import Awaitable, Callable
from typing import cast

from fastapi import APIRouter, Depends, Request
from fastapi.encoders import jsonable_encoder
from fastapi.responses import JSONResponse
from starlette.status import HTTP_200_OK, HTTP_404_NOT_FOUND, HTTP_500_INTERNAL_SERVER_ERROR

from app.core import constant
from app.modules.accounts.application.dto import AccountView, ListAccounts
from app.modules.accounts.application.ports import AccountReadError
from app.modules.accounts.application.use_cases import AccountUseCases
from app.schemas.user import UserOutData, UserResponse
from app.utils.app_exceptions import ERROR_RESPONSES, AppExceptionCase, response_4xx


def create_router(
    get_accounts: Callable[[Request], AccountUseCases],
    current_account: Callable[..., Awaitable[AccountView]],
) -> APIRouter:
    router = APIRouter()

    @router.get(
        "",
        status_code=HTTP_200_OK,
        response_model=UserResponse,
        responses=ERROR_RESPONSES,
        name="users:all",
    )
    async def read_users(
        skip: int | None = 0,
        limit: int | None = 100,
        accounts: AccountUseCases = Depends(get_accounts),
    ) -> JSONResponse:
        # Preserve the nullable OpenAPI types. Omitted HTTP values get the integer defaults.
        try:
            users = await accounts.list_accounts(ListAccounts(skip=cast(int, skip), limit=cast(int, limit)))
        except AccountReadError as error:
            raise AppExceptionCase(
                status_code=HTTP_500_INTERNAL_SERVER_ERROR,
                context={"reason": error.reason, "code": error.code},
            ) from None

        if not users:
            raise response_4xx(
                status_code=HTTP_404_NOT_FOUND,
                context={"reason": "There are no user lists matched filter."},
            )

        return JSONResponse(
            content={"message": "Filtered users.", "data": jsonable_encoder([UserOutData.model_validate(user) for user in users])},
        )

    @router.get(
        "/{user_id}",
        status_code=HTTP_200_OK,
        response_model=UserResponse,
        responses=ERROR_RESPONSES,
        dependencies=[Depends(current_account)],
        name="user:info-by-id",
    )
    async def read_user_by_id(user_id: int, accounts: AccountUseCases = Depends(get_accounts)) -> JSONResponse:
        try:
            account = await accounts.get_account_by_id(user_id)
        except AccountReadError as error:
            raise AppExceptionCase(
                status_code=HTTP_500_INTERNAL_SERVER_ERROR,
                context={"reason": error.reason, "code": error.code},
            ) from None
        if account is None:
            raise response_4xx(
                status_code=HTTP_404_NOT_FOUND,
                context={"reason": constant.FAIL_VALIDATION_MATCHED_USER_ID},
            )
        return JSONResponse(
            content={"message": constant.SUCCESS_MATCHED_USER_ID, "data": jsonable_encoder(UserOutData.model_validate(account))},
        )

    return router
