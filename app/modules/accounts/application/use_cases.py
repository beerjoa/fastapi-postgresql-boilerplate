from collections.abc import Callable

from app.modules.accounts.application.dto import UNSET, AccountView, AuthResult, ListAccounts, SignIn, SignUp, TokenClaims, Unset, UpdateAccount
from app.modules.accounts.application.ports import (
    AccountUnitOfWork,
    ActiveAccountNotFound,
    DuplicateAccount,
    InvalidPassword,
    PasswordHasher,
    TokenService,
)
from app.modules.accounts.domain.model import Account
from app.modules.accounts.public import AuthenticatedPrincipal


def _view(a: Account) -> AccountView:
    return AccountView(
        id=a.id,
        username=a.username,
        email=a.email,
        created_at=a.created_at,
        updated_at=a.updated_at,
        deleted_at=a.deleted_at,
    )


def _changed(requested: str | None | Unset, stored: str) -> str | None | Unset:
    """``UNSET`` when nothing needs writing. An explicit ``None`` never equals a stored value, so it still reaches the database."""
    return UNSET if requested is UNSET or requested == stored else requested


def _require_matching_email(account: Account | None, email: str) -> Account:
    if account is None or account.email != email:
        raise ActiveAccountNotFound()
    return account


class AccountUseCases:
    def __init__(self, unit_of_work: Callable[[], AccountUnitOfWork], tokens: TokenService, passwords: PasswordHasher) -> None:
        self._unit_of_work = unit_of_work
        self._tokens = tokens
        self._passwords = passwords

    async def sign_in(self, command: SignIn) -> AuthResult:
        async with self._unit_of_work() as uow:
            match = await uow.accounts.find_sign_in_account(command.email)
        if match is None:
            raise ActiveAccountNotFound()
        account, credential = match
        if not self._passwords.verify(command.password, credential):
            raise InvalidPassword()

        assert account.id is not None
        token = self._tokens.issue(account_id=account.id, username=account.username, email=account.email)
        return AuthResult(account=_view(account), access_token=token)

    async def sign_up(self, command: SignUp) -> AuthResult:
        """One unit of work. The token is issued before the commit, so a token failure leaves no account behind (legacy committed first)."""
        async with self._unit_of_work() as uow:
            if await uow.accounts.has_active_duplicate(command.username, command.email):
                raise DuplicateAccount()
            credential = self._passwords.hash(command.password)  # legacy also hashes while its one connection is checked out
            account = await uow.accounts.add(command.username, command.email, credential)
            assert account.id is not None
            token = self._tokens.issue(account_id=account.id, username=account.username, email=account.email)
            result = AuthResult(account=_view(account), access_token=token)  # fully built before the commit
            await uow.commit()
        return result

    async def update_me(self, claims: TokenClaims, command: UpdateAccount) -> AccountView:
        """One unit of work and one commit on the actor's own active row, locked first. Like legacy, a request that changes nothing still commits but issues no UPDATE, so the DB trigger leaves ``updated_at`` alone."""
        password = command.password
        credential = self._passwords.hash(password) if isinstance(password, str) and password else None  # before the session opens
        async with self._unit_of_work() as uow:
            current = _require_matching_email(await uow.accounts.lock_active_by_id(claims.account_id), claims.email)
            username = _changed(command.username, current.username)
            email = _changed(command.email, current.email)
            if username is UNSET and email is UNSET and credential is None:
                result = _view(current)
            else:
                result = _view(await uow.accounts.update(claims.account_id, username=username, email=email, credential=credential))
            await uow.commit()
        return result

    async def delete_me(self, claims: TokenClaims) -> AccountView:
        async with self._unit_of_work() as uow:
            _require_matching_email(await uow.accounts.lock_active_by_id(claims.account_id), claims.email)
            result = _view(await uow.accounts.deactivate(claims.account_id))
            await uow.commit()
        return result

    async def list_accounts(self, query: ListAccounts) -> list[AccountView]:
        async with self._unit_of_work() as uow:  # a read: never committed
            accounts = await uow.accounts.list_page(query.skip, query.limit)
        return [_view(a) for a in accounts]

    async def get_account_by_id(self, account_id: int) -> AccountView | None:
        async with self._unit_of_work() as uow:
            account = await uow.accounts.get_by_id(account_id)
        return _view(account) if account is not None else None

    async def resolve_legacy_account(self, token: str) -> AccountView:
        """Legacy ``/auth/info`` rules: the account is found by the e-mail claim alone; the id claim is not consulted."""
        claims = self._tokens.decode_legacy(token)  # a bad credential never opens storage
        async with self._unit_of_work() as uow:
            account = await uow.accounts.find_active_by_email(claims.email)
            if account is None:
                raise ActiveAccountNotFound()
        return _view(account)

    async def authenticate_account_write(self, token: str) -> TokenClaims:
        claims = self._tokens.decode_legacy(token)
        async with self._unit_of_work() as uow:
            _require_matching_email(await uow.accounts.find_active_by_id(claims.account_id), claims.email)
        return claims

    async def authenticate_principal(self, token: str) -> AuthenticatedPrincipal:
        """Strict contract for future consumers: the active row of the claimed id must still carry the claimed e-mail."""
        claims = self._tokens.decode_strict(token)
        async with self._unit_of_work() as uow:
            account = await uow.accounts.find_active_by_id(claims.account_id)
            if account is None or account.email != claims.email:
                raise ActiveAccountNotFound()
        return AuthenticatedPrincipal(account_id=claims.account_id)
