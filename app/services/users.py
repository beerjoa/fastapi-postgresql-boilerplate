import logging

from fastapi import Depends
from fastapi.encoders import jsonable_encoder
from starlette.status import HTTP_200_OK

from app.api.dependencies.database import get_repository
from app.core import constant
from app.database.repositories.users import UsersRepository
from app.models.user import User
from app.schemas.user import (
    UserInUpdate,
    UserOutData,
    UserResponse,
)
from app.services.base import BaseService
from app.utils import ServiceResult, return_service

logger = logging.getLogger(__name__)


class UsersService(BaseService):
    @return_service
    async def update_user(
        self,
        token_user: User,
        user_in: UserInUpdate,
        users_repo: UsersRepository = Depends(get_repository(UsersRepository)),
    ) -> UserResponse:
        updated_user = await users_repo.update_user(user=token_user, user_in=user_in)

        return dict(
            status_code=HTTP_200_OK,
            content={
                "message": constant.SUCCESS_UPDATE_USER,
                "data": jsonable_encoder(UserOutData.model_validate(updated_user)),
            },
        )

    @return_service
    async def delete_user(
        self,
        token_user: User,
        users_repo: UsersRepository = Depends(get_repository(UsersRepository)),
    ) -> ServiceResult:
        deleted_user = await users_repo.delete_user(user=token_user)

        return dict(
            status_code=HTTP_200_OK,
            content={
                "message": constant.SUCCESS_DELETE_USER,
                "data": jsonable_encoder(UserOutData.model_validate(deleted_user).model_dump()),
            },
        )
