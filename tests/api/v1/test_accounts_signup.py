"""ACC-06 signup.

Part 1 pins the v1 behavior over HTTP and a real database. It passed unchanged on the legacy route and must keep passing.
Part 2 (``test_atomic_*``) covers the one approved change: the token is issued before the commit, so a token failure leaves no row.
Part 3 (``test_ordered_*``) checks the use case and the adapter with fake ports and sessions. Credentials are synthetic.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from types import SimpleNamespace

import bcrypt
import pytest
from jose import jwt
from sqlalchemy import event, text
from sqlalchemy.exc import DatabaseError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.sql.dml import Insert

from app.modules.accounts.application.dto import AuthResult, SignUp
from app.modules.accounts.application.ports import AccountWriteError, DuplicateAccount
from app.modules.accounts.application.use_cases import AccountUseCases
from app.modules.accounts.domain.model import Account, AccountId, Credential
from app.modules.accounts.infrastructure.persistence import SqlAlchemyAccountRepository, SqlAlchemyAccountUnitOfWork
from app.modules.accounts.infrastructure.tokens import JoseTokenService
from tests import synthetic as syn
from tests.helpers import USER_A, USER_B, bearer, count_users, fetch_user_row

API = "/api/v1"
SIGNUP = f"{API}/auth/signup"
DB_ERROR = {"app_exception": "AppExceptionCase", "context": {"reason": "Database error", "code": "database_error"}}
DUPLICATE = {"app_exception": "Response4XX", "context": {"reason": "There is a duplicate user already."}}
TIMESTAMP_FIELDS = ("created_at", "updated_at", "deleted_at")


def _insert_deleted_row(db, *, username: str, email: str) -> None:
    with db.begin() as connection:
        connection.execute(
            text("INSERT INTO users (username, email, salt, hashed_password, deleted_at) VALUES (:u, :e, 's', 'h', now())"),
            {"u": username, "e": email},
        )


def _commit_counter(initialized_app) -> tuple[list[int], object]:
    engine = initialized_app.state.pool.kw["bind"].sync_engine
    commits: list[int] = []
    event.listen(engine, "commit", lambda _connection: commits.append(1))
    return commits, engine.pool


# --------------------------------------------------------------------------- part 1: v1 behavior pinned over HTTP and a real database


@pytest.mark.asyncio
async def test_signup_response_shape_and_stored_row(client, db, initialized_app, monkeypatch) -> None:
    from app.core import security  # imported late: the settings guard must run before the first app import

    commits, pool = _commit_counter(initialized_app)
    checked_out_while_hashing: list[int] = []
    original_hash = security.get_password_hash

    def spy(value: str) -> str:
        checked_out_while_hashing.append(pool.checkedout())
        return original_hash(value)

    monkeypatch.setattr(security, "get_password_hash", spy)

    response = await client.post(SIGNUP, json=USER_A)

    assert response.status_code == 201
    body = response.json()
    assert set(body) == {"message", "data"}
    assert body["message"] == "Signed up successfully."
    data = body["data"]
    assert set(data) == {"id", "username", "email", "created_at", "updated_at", "deleted_at", "token"}
    assert (data["id"], data["username"], data["email"]) == (1, USER_A["username"], USER_A["email"])
    assert data["created_at"].endswith("Z")
    assert data["updated_at"] is None  # legacy sends an explicit NULL, so the column default does not apply
    assert data["deleted_at"] is None
    assert set(data["token"]) == {"access_token", "token_type"}
    assert data["token"]["token_type"] == "bearer"
    assert len(commits) == 1
    assert checked_out_while_hashing == [1]  # legacy keeps its one connection while hashing
    assert pool.checkedout() == 0
    assert count_users(db) == 1
    row = fetch_user_row(db, 1)
    assert row is not None
    assert row["deleted_at"] is None
    assert (row["salt"], row["hashed_password"]) != (None, None)


@pytest.mark.asyncio
async def test_signup_stored_updated_at_is_null(client, db) -> None:
    await client.post(SIGNUP, json=USER_A)
    with db.connect() as connection:
        assert connection.execute(text("SELECT updated_at, deleted_at FROM users")).one() == (None, None)


@pytest.mark.asyncio
async def test_signup_token_and_hash_interoperate_with_legacy_rules(client, db) -> None:
    data = (await client.post(SIGNUP, json=USER_A)).json()["data"]
    access_token = data["token"]["access_token"]

    claims = jwt.decode(access_token, syn.SYNTHETIC_SECRET, algorithms=["HS256"])
    assert set(claims) == {"id", "username", "email", "exp", "sub"}
    assert (claims["id"], claims["username"], claims["email"], claims["sub"]) == (data["id"], USER_A["username"], USER_A["email"], "access")
    assert 25 * 60 < claims["exp"] - time.time() <= 30 * 60 + 5

    row = fetch_user_row(db, data["id"])
    assert row is not None
    assert row["hashed_password"].startswith("$2b$12$")
    assert bcrypt.checkpw((row["salt"] + USER_A["password"]).encode(), row["hashed_password"].encode())

    info = await client.get(f"{API}/auth/info", headers=bearer(access_token))
    assert info.status_code == 200
    assert info.json()["data"]["email"] == USER_A["email"]
    rebuilt = syn.build_legacy_token(user_id=data["id"], username=USER_A["username"], email=USER_A["email"])
    assert (await client.get(f"{API}/auth/info", headers=bearer(rebuilt))).status_code == 200
    signin = await client.post(f"{API}/auth/signin", json={"email": USER_A["email"], "password": USER_A["password"]})
    assert signin.status_code == 200


@pytest.mark.asyncio
async def test_signup_duplicate_of_a_synthetic_legacy_row_is_rejected(client, db) -> None:
    with db.begin() as connection:
        connection.execute(
            text("INSERT INTO users (username, email, salt, hashed_password) VALUES (:u, :e, :s, :h)"),
            {"u": syn.LEGACY_USERNAME, "e": syn.LEGACY_EMAIL, "s": syn.LEGACY_SALT, "h": syn.build_legacy_hash()},
        )
    response = await client.post(SIGNUP, json={"username": syn.LEGACY_USERNAME, "email": "other@example.test", "password": "x"})
    assert (response.status_code, response.json()) == (400, DUPLICATE)
    assert count_users(db) == 1


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "other",
    [
        pytest.param({"email": "different@example.test"}, id="same-username"),
        pytest.param({"username": "different_synthetic"}, id="same-email"),
        pytest.param({}, id="same-both"),
    ],
)
async def test_signup_active_duplicate_is_400_and_leaves_no_trace(client, db, initialized_app, other) -> None:
    assert (await client.post(SIGNUP, json=USER_A)).status_code == 201
    commits, pool = _commit_counter(initialized_app)

    response = await client.post(SIGNUP, json={**USER_A, **other})

    assert (response.status_code, response.json()) == (400, DUPLICATE)
    assert commits == []
    assert pool.checkedout() == 0
    assert count_users(db) == 1
    assert (await client.post(SIGNUP, json=USER_B)).json()["data"]["id"] == 2  # a rejected signup consumes no id


@pytest.mark.asyncio
async def test_signup_does_not_normalize_case(client, db) -> None:
    await client.post(SIGNUP, json=USER_A)
    response = await client.post(SIGNUP, json={"username": USER_A["username"].upper(), "email": USER_A["email"].upper(), "password": "pw"})
    assert response.status_code == 201
    assert count_users(db) == 2


@pytest.mark.asyncio
async def test_signup_accepts_empty_strings_and_unicode(client, db) -> None:
    assert (await client.post(SIGNUP, json={"username": "", "email": "", "password": ""})).status_code == 201
    unicode_user = {"username": "유저", "email": "u@example.test", "password": "비밀"}
    response = await client.post(SIGNUP, json=unicode_user)
    assert response.status_code == 201
    assert response.json()["data"]["username"] == "유저"
    assert count_users(db) == 2


@pytest.mark.asyncio
@pytest.mark.parametrize("missing", ["username", "email", "password"])
async def test_signup_validation_error_is_422(client, db, missing) -> None:
    payload = {key: value for key, value in USER_A.items() if key != missing}
    response = await client.post(SIGNUP, json=payload)
    assert response.status_code == 422
    assert list(response.json()) == ["detail"]
    assert count_users(db) == 0


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "collision",
    [
        pytest.param({"username": USER_A["username"], "email": USER_A["email"]}, id="username-and-email"),
        pytest.param({"username": USER_A["username"], "email": "deleted@example.test"}, id="username-only"),
        pytest.param({"username": "deleted_synthetic", "email": USER_A["email"]}, id="email-only"),
    ],
)
async def test_signup_over_a_deleted_row_follows_the_schema(client, db, target, collision) -> None:
    _insert_deleted_row(db, **collision)

    response = await client.post(SIGNUP, json=USER_A)

    if target.variant == "historical_unique_indexes":  # the unique index also covers deleted rows, so the INSERT fails
        assert (response.status_code, response.json()) == (500, DB_ERROR)
        assert count_users(db) == 1
    else:
        assert response.status_code == 201
        assert response.json()["data"]["id"] == 2
        assert count_users(db) == 2


@pytest.mark.asyncio
async def test_signup_commit_failure_is_a_sanitized_500_with_no_row(client, db, initialized_app, monkeypatch) -> None:
    async def fail_commit(_session) -> None:
        error = RuntimeError("synthetic driver error")
        error.__context__ = RuntimeError("synthetic driver context")
        raise DatabaseError("synthetic statement", {"value": "synthetic argument"}, error, code="synthetic-code")

    monkeypatch.setattr(AsyncSession, "commit", fail_commit)

    response = await client.post(SIGNUP, json=USER_A)

    assert (response.status_code, response.json()) == (500, DB_ERROR)
    assert "synthetic" not in response.text
    assert count_users(db) == 0
    assert initialized_app.state.pool.kw["bind"].sync_engine.pool.checkedout() == 0


@pytest.mark.asyncio
async def test_signup_duplicate_check_failure_is_a_sanitized_500(client, db, monkeypatch) -> None:
    async def fail_execute(_session, _statement, *_args, **_kwargs):
        raise DatabaseError("synthetic statement", {"value": "synthetic argument"}, RuntimeError("synthetic driver error"), code="synthetic-code")

    monkeypatch.setattr(AsyncSession, "execute", fail_execute)

    response = await client.post(SIGNUP, json=USER_A)

    assert (response.status_code, response.json()) == (500, DB_ERROR)
    assert "synthetic" not in response.text


# --------------------------------------------------------------------------- part 2: the approved change, token before commit


@pytest.mark.asyncio
async def test_atomic_token_failure_leaves_no_row_and_no_connection(client, db, initialized_app, monkeypatch) -> None:
    commits, pool = _commit_counter(initialized_app)

    def fail_issue(*_args, **_kwargs) -> str:
        raise RuntimeError("synthetic token failure")

    monkeypatch.setattr(JoseTokenService, "issue", fail_issue)

    with pytest.raises(RuntimeError, match="synthetic token failure"):
        await client.post(SIGNUP, json=USER_A)

    assert count_users(db) == 0
    assert commits == []
    assert pool.checkedout() == 0


@pytest.mark.asyncio
async def test_atomic_token_failure_consumes_no_account_for_a_retry(client, db, monkeypatch) -> None:
    with monkeypatch.context() as patch:
        patch.setattr(JoseTokenService, "issue", lambda *_a, **_k: (_ for _ in ()).throw(RuntimeError("synthetic token failure")))
        with pytest.raises(RuntimeError):
            await client.post(SIGNUP, json=USER_A)

    assert (await client.post(SIGNUP, json=USER_A)).status_code == 201  # not a duplicate: nothing was committed
    assert count_users(db) == 1


@pytest.mark.asyncio
async def test_atomic_insert_failure_is_a_sanitized_500_with_no_row(client, db, initialized_app, monkeypatch) -> None:
    original_execute = AsyncSession.execute

    async def execute(session, statement, *args, **kwargs):
        if isinstance(statement, Insert):
            raise DatabaseError("synthetic statement", {"value": "synthetic argument"}, RuntimeError("synthetic driver error"), code="synthetic-code")
        return await original_execute(session, statement, *args, **kwargs)

    monkeypatch.setattr(AsyncSession, "execute", execute)

    response = await client.post(SIGNUP, json=USER_A)

    assert (response.status_code, response.json()) == (500, DB_ERROR)
    assert "synthetic" not in response.text
    assert count_users(db) == 0
    assert initialized_app.state.pool.kw["bind"].sync_engine.pool.checkedout() == 0


@pytest.mark.asyncio
async def test_atomic_success_commits_exactly_once_after_the_token(client, initialized_app, monkeypatch) -> None:
    commits, _pool = _commit_counter(initialized_app)
    seen_commits_at_issue: list[int] = []
    original_issue = JoseTokenService.issue

    def issue(service, **claims) -> str:
        seen_commits_at_issue.append(len(commits))
        return original_issue(service, **claims)

    monkeypatch.setattr(JoseTokenService, "issue", issue)

    assert (await client.post(SIGNUP, json=USER_A)).status_code == 201
    assert seen_commits_at_issue == [0]
    assert len(commits) == 1


# --------------------------------------------------------------------------- part 3: ordered effects with fake ports and sessions


T0 = None


@dataclass
class Log:
    events: list[str] = field(default_factory=list)


class FakeRepository:
    def __init__(self, log: Log, *, duplicate: bool = False, add_error: Exception | None = None) -> None:
        self._log, self._duplicate, self._add_error = log, duplicate, add_error

    async def has_active_duplicate(self, username: str, email: str) -> bool:
        self._log.events.append(f"duplicate:{username}:{email}")
        return self._duplicate

    async def add(self, username: str, email: str, credential: Credential) -> Account:
        self._log.events.append(f"add:{credential.salt}")
        if self._add_error is not None:
            raise self._add_error
        return Account(id=AccountId(7), username=username, email=email, created_at=T0, updated_at=None, deleted_at=None)


class FakeUnitOfWork:
    def __init__(self, log: Log, repository: FakeRepository, commit_error: Exception | None = None) -> None:
        self._log, self.accounts, self._commit_error = log, repository, commit_error

    async def __aenter__(self) -> FakeUnitOfWork:
        self._log.events.append("enter")
        return self

    async def __aexit__(self, exc_type, exc, tb) -> None:
        self._log.events.append(f"exit:{exc_type.__name__ if exc_type else None}")

    async def commit(self) -> None:
        self._log.events.append("commit")
        if self._commit_error is not None:
            raise self._commit_error


class FakeHasher:
    def __init__(self, log: Log, error: Exception | None = None) -> None:
        self._log, self._error = log, error

    def hash(self, plain: str) -> Credential:
        self._log.events.append("hash")
        if self._error is not None:
            raise self._error
        return Credential(salt="salt", digest=f"digest:{plain}")


class FakeTokens:
    def __init__(self, log: Log, error: Exception | None = None) -> None:
        self._log, self._error = log, error

    def issue(self, *, account_id: int, username: str, email: str) -> str:
        self._log.events.append(f"issue:{account_id}")
        if self._error is not None:
            raise self._error
        return "synthetic-token"


COMMAND = SignUp(username="synthetic_user", email="synthetic@example.test", password="synthetic-secret")


def _use_cases(log: Log, *, duplicate=False, add_error=None, commit_error=None, hash_error=None, token_error=None) -> tuple[AccountUseCases, list[FakeUnitOfWork]]:
    made: list[FakeUnitOfWork] = []

    def factory() -> FakeUnitOfWork:
        made.append(FakeUnitOfWork(log, FakeRepository(log, duplicate=duplicate, add_error=add_error), commit_error))
        return made[-1]

    return AccountUseCases(factory, FakeTokens(log, token_error), FakeHasher(log, hash_error)), made


@pytest.mark.asyncio
async def test_ordered_success_effects() -> None:
    log = Log()
    use_cases, made = _use_cases(log)

    result = await use_cases.sign_up(COMMAND)

    assert log.events == ["enter", "duplicate:synthetic_user:synthetic@example.test", "hash", "add:salt", "issue:7", "commit", "exit:None"]
    assert len(made) == 1
    assert isinstance(result, AuthResult)
    assert (result.account.id, result.account.username, result.account.email) == (7, "synthetic_user", "synthetic@example.test")
    assert result.access_token == "synthetic-token"
    assert "synthetic-secret" not in repr(COMMAND)
    assert "synthetic-token" not in repr(result)


@pytest.mark.asyncio
async def test_ordered_duplicate_stops_before_hashing() -> None:
    log = Log()
    use_cases, _ = _use_cases(log, duplicate=True)

    with pytest.raises(DuplicateAccount):
        await use_cases.sign_up(COMMAND)

    assert log.events == ["enter", "duplicate:synthetic_user:synthetic@example.test", "exit:DuplicateAccount"]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("failure", "expected"),
    [
        pytest.param({"hash_error": ValueError("h")}, ["enter", "duplicate", "hash", "exit:ValueError"], id="hash"),
        pytest.param({"add_error": AccountWriteError()}, ["enter", "duplicate", "hash", "add", "exit:AccountWriteError"], id="add"),
        pytest.param({"token_error": RuntimeError("t")}, ["enter", "duplicate", "hash", "add", "issue", "exit:RuntimeError"], id="token"),
        pytest.param({"commit_error": AccountWriteError()}, ["enter", "duplicate", "hash", "add", "issue", "commit", "exit:AccountWriteError"], id="commit"),
    ],
)
async def test_ordered_failure_never_reaches_the_next_effect(failure, expected) -> None:
    log = Log()
    use_cases, made = _use_cases(log, **failure)

    with pytest.raises((ValueError, AccountWriteError, RuntimeError)):
        await use_cases.sign_up(COMMAND)

    assert [event.split(":")[0] if not event.startswith("exit") else event for event in log.events] == expected
    assert len(made) == 1
    assert log.events.count("commit") == (1 if "commit_error" in failure else 0)  # a failed token never commits


class DriverError(DatabaseError):
    def __init__(self) -> None:
        super().__init__("synthetic statement", {"value": "synthetic argument"}, RuntimeError("synthetic driver error"), code="synthetic-code")


@pytest.mark.asyncio
async def test_ordered_adapter_translates_insert_failure_without_chaining() -> None:
    async def execute(_statement):
        raise DriverError()

    repository = SqlAlchemyAccountRepository(SimpleNamespace(execute=execute))  # type: ignore[arg-type]

    with pytest.raises(AccountWriteError) as raised:
        await repository.add("u", "e@example.test", Credential(salt="s", digest="d"))

    assert (raised.value.code, raised.value.reason) == ("database_error", "Database error")
    assert raised.value.__cause__ is None
    assert raised.value.__context__ is None
    assert "synthetic" not in repr(raised.value)


@pytest.mark.asyncio
async def test_ordered_adapter_translates_commit_failure_without_chaining() -> None:
    async def commit() -> None:
        raise DriverError()

    async def close() -> None:
        return None

    unit_of_work = SqlAlchemyAccountUnitOfWork(lambda: SimpleNamespace(commit=commit, close=close))  # type: ignore[arg-type, return-value]
    async with unit_of_work:
        with pytest.raises(AccountWriteError) as raised:
            await unit_of_work.commit()

    assert raised.value.__cause__ is None
    assert raised.value.__context__ is None


@pytest.mark.asyncio
async def test_ordered_adapter_lets_other_driver_errors_propagate() -> None:
    async def execute(_statement):
        raise ZeroDivisionError("not a database error")

    repository = SqlAlchemyAccountRepository(SimpleNamespace(execute=execute))  # type: ignore[arg-type]

    with pytest.raises(ZeroDivisionError):
        await repository.add("u", "e@example.test", Credential(salt="s", digest="d"))
