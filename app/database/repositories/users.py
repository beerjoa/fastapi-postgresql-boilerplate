from sqlalchemy import and_, func, select
from sqlalchemy.ext.asyncio import AsyncConnection

from app.database.repositories.base import BaseRepository, db_error_handler
from app.models.user import User
from app.schemas.user import UserInUpdate


class UsersRepository(BaseRepository):
    def __init__(self, conn: AsyncConnection) -> None:
        super().__init__(conn)

    @db_error_handler
    async def get_user_by_email(self, *, email: str) -> User:
        query = select(User).where(and_(User.email == email, User.deleted_at.is_(None)))

        raw_result = await self.connection.execute(query)
        result = raw_result.fetchone()

        return result.User if result is not None else result

    @db_error_handler
    async def update_user(self, *, user: User, user_in: UserInUpdate) -> User:
        user_in_obj = user_in.model_dump(exclude_unset=True)
        if user_in.password:
            user.change_password(user_in.password)

        for key, val in user_in_obj.items():
            setattr(user, key, val)

        self.connection.add(user)
        await self.connection.commit()
        await self.connection.refresh(user)
        return user

    @db_error_handler
    async def delete_user(self, *, user: User) -> User:
        user.deleted_at = func.now()

        self.connection.add(user)
        await self.connection.commit()
        await self.connection.refresh(user)
        return user
