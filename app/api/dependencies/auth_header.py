"""The ``Authorization`` header contract shared by legacy and account routes.

Only the header is parsed here: no token is verified and no database or ORM type is imported.
"""

from fastapi import Depends, Request, Security
from fastapi.exceptions import HTTPException
from fastapi.security import APIKeyHeader
from starlette.status import HTTP_403_FORBIDDEN

from app.core import constant, settings
from app.core.config import get_app_settings
from app.core.settings.app import AppSettings

AUTH_HEADER_KEY = settings.auth_header_key


class RWAPIKeyHeader(APIKeyHeader):
    async def __call__(self, request: Request) -> str | None:
        try:
            return await super().__call__(request)
        except HTTPException as auth_exc:
            raise HTTPException(
                status_code=auth_exc.status_code,
                detail=constant.FAIL_AUTH_CHECK,
            )


def get_auth_token_from_header(
    api_key: str = Security(RWAPIKeyHeader(name=AUTH_HEADER_KEY)),
    settings: AppSettings = Depends(get_app_settings),
) -> str:
    try:
        token_prefix, token = api_key.split(" ")
    except ValueError:
        raise HTTPException(
            status_code=HTTP_403_FORBIDDEN,
            detail=constant.FAIL_AUTH_INVALID_TOKEN_PREFIX,
        )

    if token_prefix != settings.jwt_token_prefix:
        raise HTTPException(
            status_code=HTTP_403_FORBIDDEN,
            detail=constant.FAIL_AUTH_INVALID_TOKEN_PREFIX,
        )

    return token
