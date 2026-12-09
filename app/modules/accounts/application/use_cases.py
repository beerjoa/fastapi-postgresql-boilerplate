from collections.abc import Callable

from app.modules.accounts.application.dto import AccountView, ListAccounts
from app.modules.accounts.application.ports import AccountUnitOfWork


class AccountUseCases:
    def __init__(self, unit_of_work: Callable[[], AccountUnitOfWork]) -> None:
        self._unit_of_work = unit_of_work

    async def list_accounts(self, query: ListAccounts) -> list[AccountView]:
        async with self._unit_of_work() as uow:  # a read: never committed
            accounts = await uow.accounts.list_page(query.skip, query.limit)
        return [
            AccountView(
                id=a.id,
                username=a.username,
                email=a.email,
                created_at=a.created_at,
                updated_at=a.updated_at,
                deleted_at=a.deleted_at,
            )
            for a in accounts
        ]
