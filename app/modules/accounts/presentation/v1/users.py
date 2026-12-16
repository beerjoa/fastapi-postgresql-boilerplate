from collections.abc import Awaitable, Callable
from typing import cast

from fastapi import APIRouter, Depends, Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import HTTPException
from fastapi.responses import JSONResponse
from starlette.status import HTTP_200_OK, HTTP_400_BAD_REQUEST, HTTP_404_NOT_FOUND, HTTP_500_INTERNAL_SERVER_ERROR

from app.core import constant
from app.modules.accounts.application.dto import UNSET, AccountView, ListAccounts, TokenClaims, UpdateAccount
from app.modules.accounts.application.ports import AccountReadError, AccountWriteError, ActiveAccountNotFound
from app.modules.accounts.application.use_cases import AccountUseCases
from app.modules.accounts.presentation.v1.schemas import UserInUpdate, UserOutData, UserResponse
from app.utils.app_exceptions import ERROR_RESPONSES, AppExceptionCase, response_4xx


def create_router(
    get_accounts: Callable[[Request], AccountUseCases],
    current_account: Callable[..., Awaitable[AccountView]],
    current_account_writer: Callable[..., Awaitable[TokenClaims]],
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

    @router.patch(
        "",
        status_code=HTTP_200_OK,
        response_model=UserResponse,
        responses=ERROR_RESPONSES,
        name="user:patch-by-id",
    )
    async def update_user(
        *,
        user_in: UserInUpdate,
        claims: TokenClaims = Depends(current_account_writer),
        accounts: AccountUseCases = Depends(get_accounts),
    ) -> JSONResponse:
        # The target is the authenticated account only; a body ``id`` is not read. Unsent fields stay UNSET, a sent ``null`` stays None.
        sent = user_in.model_fields_set
        command = UpdateAccount(
            username=user_in.username if "username" in sent else UNSET,
            email=user_in.email if "email" in sent else UNSET,
            password=user_in.password if "password" in sent else UNSET,
        )
        try:
            updated = await accounts.update_me(claims, command)
        except ActiveAccountNotFound:
            raise HTTPException(status_code=HTTP_400_BAD_REQUEST, detail=constant.FAIL_VALIDATION_MATCHED_USER_EMAIL) from None
        except (AccountReadError, AccountWriteError) as error:
            raise AppExceptionCase(
                status_code=HTTP_500_INTERNAL_SERVER_ERROR,
                context={"reason": error.reason, "code": error.code},
            ) from None
        return JSONResponse(
            content={"message": constant.SUCCESS_UPDATE_USER, "data": jsonable_encoder(UserOutData.model_validate(updated))},
        )

    @router.delete(
        "",
        status_code=HTTP_200_OK,
        response_model=UserResponse,
        responses=ERROR_RESPONSES,
        name="user:delete-by-id",
    )
    async def delete_user(
        claims: TokenClaims = Depends(current_account_writer),
        accounts: AccountUseCases = Depends(get_accounts),
    ) -> JSONResponse:
        try:
            deleted = await accounts.delete_me(claims)
        except ActiveAccountNotFound:
            raise HTTPException(status_code=HTTP_400_BAD_REQUEST, detail=constant.FAIL_VALIDATION_MATCHED_USER_EMAIL) from None
        except (AccountReadError, AccountWriteError) as error:
            raise AppExceptionCase(
                status_code=HTTP_500_INTERNAL_SERVER_ERROR,
                context={"reason": error.reason, "code": error.code},
            ) from None
        return JSONResponse(
            content={"message": constant.SUCCESS_DELETE_USER, "data": jsonable_encoder(UserOutData.model_validate(deleted).model_dump())},
        )

    return router
