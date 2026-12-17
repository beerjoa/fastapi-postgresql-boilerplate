"""The legacy Accounts ``Authorization`` header contract.

Only the header is parsed here: no token is verified and no database or ORM type is imported.
"""

from collections.abc import Callable

from fastapi import Request, Security
from fastapi.exceptions import HTTPException
from fastapi.security import APIKeyHeader
from starlette.status import HTTP_403_FORBIDDEN

from app.core import constant


class RWAPIKeyHeader(APIKeyHeader):
    async def __call__(self, request: Request) -> str | None:
        try:
            return await super().__call__(request)
        except HTTPException as auth_exc:
            raise HTTPException(
                status_code=auth_exc.status_code,
                detail=constant.FAIL_AUTH_CHECK,
            )


def create_auth_token_dependency(header_name: str, expected_prefix: str) -> Callable[..., str]:
    def get_auth_token_from_header(api_key: str = Security(RWAPIKeyHeader(name=header_name))) -> str:
        parts = api_key.split(" ")
        if len(parts) != 2 or parts[0] != expected_prefix:
            raise HTTPException(
                status_code=HTTP_403_FORBIDDEN,
                detail=constant.FAIL_AUTH_INVALID_TOKEN_PREFIX,
            )
        return parts[1]

    return get_auth_token_from_header
