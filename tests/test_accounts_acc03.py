"""ACC-03: account token reading, ``resolve_legacy_account`` and the strict ``authenticate_principal``.

- Token adapter and use-case tests are pure (no database, no web framework).
- SQL tests run against the guarded disposable PostgreSQL from ``tests/conftest.py``.
- Every token and key here is synthetic. Failure reasons are asserted as types and fixed text, never token text.
- ``authenticate_principal`` is not routed in ACC-03; the HTTP tests only cover the legacy ``GET /auth/info``.
"""

from __future__ import annotations

from dataclasses import FrozenInstanceError, dataclass, field, fields
from datetime import UTC, datetime
from types import SimpleNamespace

import pytest
from jose import jwt

from app.modules.accounts.application.dto import AccountView, TokenClaims
from app.modules.accounts.application.ports import (
    AccountReadError,
    ActiveAccountNotFound,
    InvalidCredentials,
)
from app.modules.accounts.application.use_cases import AccountUseCases
from app.modules.accounts.domain.model import Account, AccountId
from app.modules.accounts.infrastructure.tokens import JoseTokenService
from app.modules.accounts.public import AuthenticatedPrincipal

KEY = "synthetic-acc03-key"
FAR_FUTURE = 4102444800  # 2100-01-01
T0 = datetime(2024, 1, 2, 3, 4, 5, tzinfo=UTC)


def _claims(**overrides) -> dict:
    return {"id": 7, "username": "synthetic_user", "email": "synthetic@example.test", "exp": FAR_FUTURE, "sub": "access", **overrides}


def _without(*names: str, **overrides) -> dict:
    return {k: v for k, v in _claims(**overrides).items() if k not in names}


def _encode(claims: dict, key: str = KEY, algorithm: str = "HS256") -> str:
    return jwt.encode(claims, key, algorithm=algorithm)


# --------------------------------------------------------------------------- public contract


def test_principal_carries_only_the_account_id_and_is_immutable() -> None:
    principal = AuthenticatedPrincipal(account_id=7)
    assert [f.name for f in fields(AuthenticatedPrincipal)] == ["account_id"]
    with pytest.raises(FrozenInstanceError):
        principal.account_id = 8  # type: ignore[misc]


def test_token_claims_carry_identity_only() -> None:
    assert [f.name for f in fields(TokenClaims)] == ["account_id", "email"]


# --------------------------------------------------------------------------- token adapter: legacy mode (unchanged semantics)


@pytest.mark.parametrize(
    "claims",
    [
        pytest.param(_claims(), id="current-format"),
        pytest.param(_without("sub"), id="no-sub"),
        pytest.param(_claims(sub="refresh"), id="other-sub"),
        pytest.param(_without("exp"), id="no-exp"),
        pytest.param(_claims(exp=str(FAR_FUTURE)), id="numeric-string-exp"),
        pytest.param(_claims(id="7"), id="numeric-string-id"),
        pytest.param(_claims(extra="ignored"), id="unknown-claim"),
    ],
)
def test_legacy_mode_accepts_what_the_legacy_reader_accepted(claims: dict) -> None:
    assert JoseTokenService(KEY).decode_legacy(_encode(claims)) == TokenClaims(account_id=7, email="synthetic@example.test")


@pytest.mark.parametrize(
    "claims",
    [
        pytest.param(_claims(exp=1), id="expired"),
        pytest.param(_claims(exp="soon"), id="exp-not-numeric"),
        pytest.param(_claims(id="abc"), id="id-not-numeric"),
        pytest.param(_claims(id=None), id="id-null"),
        pytest.param(_claims(username=5), id="username-not-text"),
        pytest.param(_claims(email=5), id="email-not-text"),
        pytest.param(_without("id"), id="no-id"),
        pytest.param(_without("username"), id="no-username"),
        pytest.param(_without("email"), id="no-email"),
        pytest.param(_claims(nbf=FAR_FUTURE), id="not-yet-valid"),
        pytest.param(_claims(aud="someone"), id="unexpected-audience"),
    ],
)
def test_legacy_mode_rejects_what_the_legacy_reader_rejected(claims: dict) -> None:
    with pytest.raises(InvalidCredentials):
        JoseTokenService(KEY).decode_legacy(_encode(claims))


@pytest.mark.parametrize("mode", ["decode_legacy", "decode_strict"])
def test_both_modes_reject_garbage_wrong_key_wrong_algorithm_and_missing_signature(mode: str) -> None:
    service = JoseTokenService(KEY)
    good = _encode(_claims())
    for token in ("", "not-a-jwt", good.rsplit(".", 1)[0], _encode(_claims(), key="another-key"), _encode(_claims(), algorithm="HS512")):
        with pytest.raises(InvalidCredentials):
            getattr(service, mode)(token)


@pytest.mark.parametrize("mode", ["decode_legacy", "decode_strict"])
def test_failure_is_a_fixed_reason_without_token_text_or_chained_library_errors(mode: str) -> None:
    token = _encode(_claims(), key="another-key")
    with pytest.raises(InvalidCredentials) as info:
        getattr(JoseTokenService(KEY), mode)(token)
    shown = f"{info.value!s} {info.value!r} {info.value.args}"
    assert token not in shown and KEY not in shown and token.split(".")[1] not in shown
    assert info.value.__cause__ is None and info.value.__context__ is None


# --------------------------------------------------------------------------- token adapter: strict mode


def test_strict_mode_accepts_the_current_token_format() -> None:
    assert JoseTokenService(KEY).decode_strict(_encode(_claims())) == TokenClaims(account_id=7, email="synthetic@example.test")


@pytest.mark.parametrize(
    "claims",
    [
        pytest.param(_without("exp"), id="no-exp"),
        pytest.param(_claims(exp=1), id="expired"),
        pytest.param(_claims(exp=str(FAR_FUTURE)), id="exp-string"),
        pytest.param(_claims(exp=True), id="exp-bool"),
        pytest.param(_claims(exp=float(FAR_FUTURE)), id="exp-float"),
        pytest.param(_claims(exp=None), id="exp-null"),
        pytest.param(_claims(exp=[FAR_FUTURE]), id="exp-list"),
        pytest.param(_without("sub"), id="no-purpose"),
        pytest.param(_claims(sub="refresh"), id="other-purpose"),
        pytest.param(_claims(sub=1), id="purpose-not-text"),
        pytest.param(_claims(id="7"), id="id-string"),
        pytest.param(_claims(id=True), id="id-bool"),
        pytest.param(_claims(id=7.0), id="id-float"),
        pytest.param(_claims(id=None), id="id-null"),
        pytest.param(_without("id"), id="no-id"),
        pytest.param(_claims(email=5), id="email-not-text"),
        pytest.param(_without("email"), id="no-email"),
        pytest.param(_claims(username=5), id="username-not-text"),
        pytest.param(_without("username"), id="no-username"),
        pytest.param(_claims(nbf=FAR_FUTURE), id="not-yet-valid"),
        pytest.param(_claims(aud="someone"), id="unexpected-audience"),
    ],
)
def test_strict_mode_rejects_missing_expired_wrongly_typed_or_wrong_purpose_tokens(claims: dict) -> None:
    with pytest.raises(InvalidCredentials):
        JoseTokenService(KEY).decode_strict(_encode(claims))


def test_strict_mode_rejects_the_exact_expiry_second_and_accepts_the_next() -> None:
    """python-jose only rejects ``exp < now``; strict mode must treat ``exp == now`` as expired."""
    now = FAR_FUTURE - 1000  # the real clock is far earlier, so python-jose itself accepts both tokens
    service = JoseTokenService(KEY, now=lambda: now)

    with pytest.raises(InvalidCredentials):
        service.decode_strict(_encode(_claims(exp=now)))
    with pytest.raises(InvalidCredentials):
        service.decode_strict(_encode(_claims(exp=now - 1)))
    assert service.decode_strict(_encode(_claims(exp=now + 1))) == TokenClaims(account_id=7, email="synthetic@example.test")
    assert service.decode_legacy(_encode(_claims(exp=now))).account_id == 7  # legacy never consults this clock


# --------------------------------------------------------------------------- use cases with fake ports


@dataclass
class FakeRepository:
    rows: list[Account]
    error: Exception | None = None
    calls: list[tuple[str, object]] = field(default_factory=list)

    async def find_active_by_email(self, email: str) -> Account | None:
        self.calls.append(("email", email))
        if self.error is not None:
            raise self.error
        return next((a for a in self.rows if a.is_active and a.email == email), None)

    async def find_active_by_id(self, account_id: int) -> Account | None:
        self.calls.append(("id", account_id))
        if self.error is not None:
            raise self.error
        return next((a for a in self.rows if a.is_active and a.id == account_id), None)


class FakeUnitOfWork:
    def __init__(self, repository: FakeRepository) -> None:
        self.accounts = repository
        self.entered = 0
        self.exited: list[type[BaseException] | None] = []
        self.commits = 0

    async def __aenter__(self) -> FakeUnitOfWork:
        self.entered += 1
        return self

    async def __aexit__(self, exc_type, exc, tb) -> None:
        self.exited.append(exc_type)

    async def commit(self) -> None:
        self.commits += 1


@dataclass
class FakeTokens:
    legacy: TokenClaims | Exception
    strict: TokenClaims | Exception
    calls: list[tuple[str, str]] = field(default_factory=list)

    def decode_legacy(self, token: str) -> TokenClaims:
        self.calls.append(("legacy", token))
        if isinstance(self.legacy, Exception):
            raise self.legacy
        return self.legacy

    def decode_strict(self, token: str) -> TokenClaims:
        self.calls.append(("strict", token))
        if isinstance(self.strict, Exception):
            raise self.strict
        return self.strict


def _account(n: int, *, email: str | None = None, deleted: bool = False) -> Account:
    return Account(
        id=AccountId(n),
        username=f"user{n}",
        email=email or f"user{n}@example.test",
        created_at=T0,
        updated_at=None,
        deleted_at=T0 if deleted else None,
    )


def _fixture(rows: list[Account], tokens: FakeTokens, error: Exception | None = None):
    made: list[FakeUnitOfWork] = []

    def factory() -> FakeUnitOfWork:
        made.append(FakeUnitOfWork(FakeRepository(rows, error)))
        return made[-1]

    return AccountUseCases(factory, tokens, SimpleNamespace()), made


def _view(a: Account) -> AccountView:
    return AccountView(id=a.id, username=a.username, email=a.email, created_at=a.created_at, updated_at=a.updated_at, deleted_at=a.deleted_at)


@pytest.mark.asyncio
async def test_resolve_legacy_account_looks_up_by_email_only_and_ignores_the_id_claim() -> None:
    row = _account(1, email="one@example.test")
    tokens = FakeTokens(legacy=TokenClaims(account_id=999, email="one@example.test"), strict=InvalidCredentials())
    use_cases, made = _fixture([row, _account(999)], tokens)

    view = await use_cases.resolve_legacy_account("tok")

    assert view == _view(row) and isinstance(view, AccountView)
    assert tokens.calls == [("legacy", "tok")]
    assert made[0].accounts.calls == [("email", "one@example.test")]
    assert (made[0].entered, made[0].exited, made[0].commits) == (1, [None], 0)


@pytest.mark.asyncio
async def test_resolve_legacy_account_with_a_bad_credential_never_touches_storage() -> None:
    tokens = FakeTokens(legacy=InvalidCredentials(), strict=TokenClaims(account_id=1, email="user1@example.test"))
    use_cases, made = _fixture([_account(1)], tokens)

    with pytest.raises(InvalidCredentials):
        await use_cases.resolve_legacy_account("tok")

    assert made == []


@pytest.mark.asyncio
@pytest.mark.parametrize("rows", [[], [_account(1, deleted=True)]], ids=["no-row", "only-a-deleted-row"])
async def test_resolve_legacy_account_without_an_active_row_is_a_distinct_error(rows: list[Account]) -> None:
    tokens = FakeTokens(legacy=TokenClaims(account_id=1, email="user1@example.test"), strict=InvalidCredentials())
    use_cases, made = _fixture(rows, tokens)

    with pytest.raises(ActiveAccountNotFound) as info:
        await use_cases.resolve_legacy_account("tok")

    assert not isinstance(info.value, InvalidCredentials)
    assert made[0].exited == [ActiveAccountNotFound] and made[0].commits == 0


@pytest.mark.asyncio
@pytest.mark.parametrize("method", ["resolve_legacy_account", "authenticate_account_write", "authenticate_principal"])
async def test_storage_failure_propagates_typed_and_exits_the_unit_of_work(method: str) -> None:
    claims = TokenClaims(account_id=1, email="user1@example.test")
    use_cases, made = _fixture([_account(1)], FakeTokens(legacy=claims, strict=claims), error=AccountReadError())

    with pytest.raises(AccountReadError):
        await getattr(use_cases, method)("tok")

    assert made[0].exited == [AccountReadError] and made[0].commits == 0


@pytest.mark.asyncio
async def test_authenticate_principal_returns_only_the_account_id_after_the_strict_checks() -> None:
    tokens = FakeTokens(legacy=InvalidCredentials(), strict=TokenClaims(account_id=1, email="user1@example.test"))
    use_cases, made = _fixture([_account(1), _account(2)], tokens)

    principal = await use_cases.authenticate_principal("tok")

    assert principal == AuthenticatedPrincipal(account_id=1)
    assert tokens.calls == [("strict", "tok")]  # never the lenient reader
    assert made[0].accounts.calls == [("id", 1)]  # by id, not by e-mail
    assert (made[0].entered, made[0].exited, made[0].commits) == (1, [None], 0)


@pytest.mark.asyncio
async def test_authenticate_principal_with_a_bad_credential_never_touches_storage() -> None:
    tokens = FakeTokens(legacy=TokenClaims(account_id=1, email="user1@example.test"), strict=InvalidCredentials())
    use_cases, made = _fixture([_account(1)], tokens)

    with pytest.raises(InvalidCredentials):
        await use_cases.authenticate_principal("tok")

    assert made == []


@pytest.mark.asyncio
async def test_account_write_authentication_retains_the_matching_claims() -> None:
    claims = TokenClaims(account_id=1, email="user1@example.test")
    use_cases, made = _fixture([_account(1)], FakeTokens(legacy=claims, strict=InvalidCredentials()))

    assert await use_cases.authenticate_account_write("tok") == claims
    assert made[0].commits == 0


@pytest.mark.asyncio
@pytest.mark.parametrize("method", ["authenticate_account_write", "authenticate_principal"])
@pytest.mark.parametrize(
    "rows,claim_email",
    [
        pytest.param([], "user1@example.test", id="no-row"),
        pytest.param([_account(1, deleted=True)], "user1@example.test", id="deleted"),
        pytest.param([_account(1, email="changed@example.test")], "user1@example.test", id="email-changed-since-issue"),
        pytest.param([_account(1)], "USER1@example.test", id="email-differs-in-case"),
        pytest.param([_account(2, email="user1@example.test")], "user1@example.test", id="email-belongs-to-another-id"),
    ],
)
async def test_authentication_requires_the_active_row_of_that_id_with_the_claimed_email(method: str, rows: list[Account], claim_email: str) -> None:
    claims = TokenClaims(account_id=1, email=claim_email)
    use_cases, made = _fixture(rows, FakeTokens(legacy=claims, strict=claims))

    with pytest.raises(ActiveAccountNotFound):
        await getattr(use_cases, method)("tok")

    assert made[0].commits == 0


@pytest.mark.asyncio
async def test_the_legacy_email_lookup_is_unaffected_by_the_strict_policy() -> None:
    """The same stale token: the legacy reader still resolves by e-mail, the strict one refuses."""
    row = _account(1, email="changed@example.test")
    claims = TokenClaims(account_id=1, email="changed@example.test")
    renamed = TokenClaims(account_id=1, email="old@example.test")
    use_cases, _ = _fixture([row], FakeTokens(legacy=claims, strict=renamed))

    assert (await use_cases.resolve_legacy_account("tok")).email == "changed@example.test"
    with pytest.raises(ActiveAccountNotFound):
        await use_cases.authenticate_principal("tok")


# --------------------------------------------------------------------------- SQL adapter on PostgreSQL

from sqlalchemy import text  # noqa: E402

from app.modules.accounts.infrastructure.persistence import SqlAlchemyAccountUnitOfWork  # noqa: E402
from tests import test_accounts_acc01 as acc01  # noqa: E402
from tests.test_accounts_acc01 import Probe, _seed  # noqa: E402

probe = acc01.probe  # reuse the engine-counting fixture


def _ids(db) -> dict[str, int]:
    with db.connect() as conn:
        return dict(conn.execute(text("SELECT username, id FROM users")).all())


def _token_for(user_id: int, email: str, **overrides) -> str:
    return _encode({"id": user_id, "username": "synthetic", "email": email, "exp": FAR_FUTURE, "sub": "access", **overrides})


@pytest.mark.asyncio
async def test_sql_lookups_return_active_rows_only_with_public_columns_and_no_commit(db, probe: Probe) -> None:
    _seed(db)  # kim is soft-deleted; amy's e-mail was changed to amy2
    ids = _ids(db)
    uow = SqlAlchemyAccountUnitOfWork(probe.factory)

    async with uow:
        bob = await uow.accounts.find_active_by_email("bob@example.test")
        assert (bob.id, bob.username, bob.deleted_at) == (ids["bob"], "bob", None)
        assert await uow.accounts.find_active_by_email("kim@example.test") is None  # soft-deleted
        assert await uow.accounts.find_active_by_email("amy@example.test") is None  # the old e-mail
        assert await uow.accounts.find_active_by_email("BOB@example.test") is None  # exact match, as legacy
        assert (await uow.accounts.find_active_by_id(ids["lee"])).email == "lee@example.test"
        assert await uow.accounts.find_active_by_id(ids["kim"]) is None
        assert await uow.accounts.find_active_by_id(max(ids.values()) + 1000) is None

    selects = [s.lower() for s in probe.statements if s.lstrip().upper().startswith("SELECT") and "from users" in s.lower()]
    assert len(selects) == 7
    for sql in selects:
        assert "salt" not in sql and "hash" not in sql  # credentials are never read
        assert "deleted_at is null" in sql and "order by" not in sql and "limit" not in sql and "join" not in sql
    assert probe.commits == 0 and probe.idle()


@pytest.mark.asyncio
async def test_sql_end_to_end_strict_authentication_against_real_rows(db, probe: Probe) -> None:
    from app.composition import build_account_use_cases

    _seed(db)
    ids = _ids(db)
    use_cases = build_account_use_cases(probe.factory, KEY)

    assert await use_cases.authenticate_principal(_token_for(ids["bob"], "bob@example.test")) == AuthenticatedPrincipal(account_id=ids["bob"])
    assert await use_cases.authenticate_principal(_token_for(ids["amy"], "amy2@example.test")) == AuthenticatedPrincipal(account_id=ids["amy"])
    for stale in (
        _token_for(ids["amy"], "amy@example.test"),  # e-mail changed since issue
        _token_for(ids["kim"], "kim@example.test"),  # soft-deleted
        _token_for(ids["bob"], "lee@example.test"),  # e-mail of another account
        _token_for(max(ids.values()) + 1000, "bob@example.test"),  # no such id
    ):
        with pytest.raises(ActiveAccountNotFound):
            await use_cases.authenticate_principal(stale)
    with pytest.raises(InvalidCredentials):
        await use_cases.authenticate_principal(_encode({k: v for k, v in _claims().items() if k != "exp"}))
    assert probe.commits == 0 and probe.idle()


@pytest.mark.asyncio
async def test_sql_end_to_end_legacy_resolution_ignores_id_and_exp_rules(db, probe: Probe) -> None:
    from app.composition import build_account_use_cases

    _seed(db)
    ids = _ids(db)
    use_cases = build_account_use_cases(probe.factory, KEY)

    # Unrelated id, no ``exp``, no ``sub``: the legacy reader still resolves by e-mail alone.
    loose = _encode({"id": 123456, "username": "whoever", "email": "bob@example.test"})
    view = await use_cases.resolve_legacy_account(loose)
    assert isinstance(view, AccountView) and (view.id, view.email) == (ids["bob"], "bob@example.test")
    assert (await use_cases.resolve_legacy_account(_token_for(1, "amy2@example.test"))).id == ids["amy"]
    for email in ("amy@example.test", "kim@example.test"):
        with pytest.raises(ActiveAccountNotFound):
            await use_cases.resolve_legacy_account(_token_for(1, email))
    with pytest.raises(InvalidCredentials):
        await use_cases.resolve_legacy_account(_encode(_claims(), key="another-key"))
    assert probe.commits == 0 and probe.idle()


@pytest.mark.asyncio
@pytest.mark.parametrize("lookup", ["email", "id"])
async def test_database_error_in_a_lookup_is_sanitized_and_cleaned_up(db, target, lookup: str) -> None:
    """A real ``DatabaseError`` (``users`` is not visible on this search_path); same approach as ACC-01."""
    from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
    from sqlalchemy.orm import sessionmaker
    from sqlalchemy.pool import NullPool

    from app.composition import build_account_use_cases

    engine = create_async_engine(target.async_url, poolclass=NullPool, connect_args={"server_settings": {"search_path": "pg_catalog"}})
    sessions: list[AsyncSession] = []

    def factory() -> AsyncSession:
        sessions.append(sessionmaker(bind=engine, class_=AsyncSession, expire_on_commit=False)())
        return sessions[-1]

    use_cases = build_account_use_cases(factory, KEY)
    token = _token_for(1, "someone@example.test")
    try:
        with pytest.raises(AccountReadError) as info:
            await (use_cases.authenticate_principal(token) if lookup == "id" else use_cases.resolve_legacy_account(token))
    finally:
        await engine.dispose()

    err = info.value
    assert (err.code, err.reason) == ("database_error", "Database error")
    shown = f"{err!s} {err!r} {err.args}".lower()
    for leaked in ("select", "users", "asyncpg", "sqlalchemy", "parameters", "someone@example.test"):
        assert leaked not in shown, leaked
    assert err.__cause__ is None and err.__context__ is None
    assert len(sessions) == 1 and not sessions[0].in_transaction()


# --------------------------------------------------------------------------- HTTP wiring

from tests.helpers import USER_A, bearer, signup  # noqa: E402

INFO = "/api/v1/auth/info"


@pytest.mark.asyncio
async def test_auth_info_runs_the_legacy_use_case_and_never_the_strict_one(client, monkeypatch) -> None:
    created = await signup(client, USER_A)
    seen: list[str] = []
    resolve = AccountUseCases.resolve_legacy_account

    async def observe(self, token):
        seen.append(token)
        return await resolve(self, token)

    async def forbidden(self, token):
        raise AssertionError("authenticate_principal must not be routed in ACC-03")

    monkeypatch.setattr(AccountUseCases, "resolve_legacy_account", observe)
    monkeypatch.setattr(AccountUseCases, "authenticate_principal", forbidden)

    response = await client.get(INFO, headers=bearer(created["token"]))

    assert response.status_code == 200 and response.json()["data"]["id"] == created["id"]
    assert seen == [created["token"]]


@pytest.mark.asyncio
async def test_auth_info_maps_a_storage_failure_to_the_sanitized_database_error(client, monkeypatch) -> None:
    created = await signup(client, USER_A)

    async def broken(self, token):
        raise AccountReadError()

    monkeypatch.setattr(AccountUseCases, "resolve_legacy_account", broken)

    response = await client.get(INFO, headers=bearer(created["token"]))

    assert response.status_code == 500
    assert response.json()["context"] == {"reason": "Database error", "code": "database_error"}
