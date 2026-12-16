from collections.abc import Awaitable, Callable

from fastapi import APIRouter, Depends, Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import HTTPException
from fastapi.responses import JSONResponse
from starlette.status import HTTP_200_OK, HTTP_201_CREATED, HTTP_400_BAD_REQUEST, HTTP_403_FORBIDDEN, HTTP_500_INTERNAL_SERVER_ERROR

from app.core import constant
from app.modules.accounts.application.dto import AccountView, SignIn, SignUp
from app.modules.accounts.application.ports import (
    AccountReadError,
    AccountWriteError,
    ActiveAccountNotFound,
    DuplicateAccount,
    InvalidCredentials,
    InvalidPassword,
)
from app.modules.accounts.application.use_cases import AccountUseCases
from app.modules.accounts.presentation.v1.schemas import UserAuthOutData, UserInCreate, UserInSignIn, UserOutData, UserResponse, UserTokenData
from app.utils.app_exceptions import ERROR_RESPONSES, AppExceptionCase, response_4xx


def create_account_dependency[Actor](
    get_accounts: Callable[[Request], AccountUseCases],
    get_token: Callable[..., str],
    resolve_actor: Callable[[AccountUseCases, str], Awaitable[Actor]],
) -> Callable[..., Awaitable[Actor]]:
    """Apply the same v1 HTTP error mapping to the read and write authentication policies."""

    async def current_account(
        token: str = Depends(get_token),
        accounts: AccountUseCases = Depends(get_accounts),
    ) -> Actor:
        try:
            return await resolve_actor(accounts, token)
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


def create_router(
    get_accounts: Callable[[Request], AccountUseCases],
    current_account: Callable[..., Awaitable[AccountView]],
) -> APIRouter:
    router = APIRouter()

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

    @router.post(
        path="/signin",
        status_code=HTTP_200_OK,
        response_model=UserResponse,
        responses=ERROR_RESPONSES,
        name="auth:signin",
    )
    async def signin_user(user_in: UserInSignIn, accounts: AccountUseCases = Depends(get_accounts)) -> JSONResponse:
        """
        Create new users.
        """
        try:
            result = await accounts.sign_in(SignIn(email=user_in.email, password=user_in.password))
        except ActiveAccountNotFound:
            raise response_4xx(status_code=HTTP_400_BAD_REQUEST, context={"reason": constant.FAIL_VALIDATION_MATCHED_USER_EMAIL}) from None
        except InvalidPassword:
            raise response_4xx(status_code=HTTP_400_BAD_REQUEST, context={"reason": constant.FAIL_VALIDATION_USER_WRONG_PASSWORD}) from None
        except AccountReadError as error:
            raise AppExceptionCase(
                status_code=HTTP_500_INTERNAL_SERVER_ERROR,
                context={"reason": error.reason, "code": error.code},
            ) from None

        data = UserAuthOutData.model_validate(result.account)
        data.token = UserTokenData(access_token=result.access_token, token_type="bearer")
        return JSONResponse(content={"message": constant.SUCCESS_SIGN_IN, "data": jsonable_encoder(data)})

    @router.post(
        path="/signup",
        status_code=HTTP_201_CREATED,
        response_model=UserResponse,
        responses=ERROR_RESPONSES,
        name="auth:signup",
    )
    async def signup_user(user_in: UserInCreate, accounts: AccountUseCases = Depends(get_accounts)) -> JSONResponse:
        """
        Signup new users.
        """
        try:
            result = await accounts.sign_up(SignUp(username=user_in.username, email=user_in.email, password=user_in.password))
        except DuplicateAccount:
            raise response_4xx(status_code=HTTP_400_BAD_REQUEST, context={"reason": constant.FAIL_VALIDATION_USER_DUPLICATED}) from None
        except (AccountReadError, AccountWriteError) as error:
            raise AppExceptionCase(
                status_code=HTTP_500_INTERNAL_SERVER_ERROR,
                context={"reason": error.reason, "code": error.code},
            ) from None

        data = UserAuthOutData.model_validate(result.account)
        data.token = UserTokenData(access_token=result.access_token, token_type="bearer")
        return JSONResponse(
            status_code=HTTP_201_CREATED,
            content={"message": constant.SUCCESS_SIGN_UP, "data": jsonable_encoder(data)},
        )

    return router
