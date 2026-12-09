"""ACC-01: accounts list use case, fake port, SQL read adapter, composition and import contracts.

- Fake-port and import-contract tests need no database.
- SQL tests run against the guarded disposable PostgreSQL from ``tests/conftest.py`` (both schema variants in CI).
- Route registration is not covered here: ACC-01 leaves the legacy routes untouched.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
from collections.abc import AsyncGenerator
from dataclasses import FrozenInstanceError, dataclass, field, fields
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace

import pytest
import pytest_asyncio
from fastapi import FastAPI
from sqlalchemy import event, text

from app.modules.accounts.application.dto import AccountView, ListAccounts
from app.modules.accounts.application.ports import AccountReadError
from app.modules.accounts.application.use_cases import AccountUseCases
from app.modules.accounts.domain.model import Account, AccountId

REPO_ROOT = Path(__file__).resolve().parents[1]
T0 = datetime(2024, 1, 2, 3, 4, 5, tzinfo=UTC)
PUBLIC_FIELDS = {"id", "username", "email", "created_at", "updated_at", "deleted_at"}


def _account(n: int, *, deleted: bool = False) -> Account:
    return Account(
        id=AccountId(n),
        username=f"user{n}",
        email=f"user{n}@example.test",
        created_at=T0,
        updated_at=None,
        deleted_at=T0 if deleted else None,
    )


# --------------------------------------------------------------------------- domain / DTO


def test_account_is_immutable_and_active_means_not_deleted() -> None:
    active, gone = _account(1), _account(2, deleted=True)
    assert active.is_active is True and gone.is_active is False
    with pytest.raises(FrozenInstanceError):
        active.username = "other"  # type: ignore[misc]


def test_account_and_view_carry_public_fields_only() -> None:
    assert {f.name for f in fields(Account)} == PUBLIC_FIELDS  # no salt/hash: ACC-01 never reads credentials
    assert {f.name for f in fields(AccountView)} == PUBLIC_FIELDS
    assert ListAccounts() == ListAccounts(skip=0, limit=100)  # legacy defaults


# --------------------------------------------------------------------------- use case with a fake port


@dataclass
class FakeRepository:
    rows: list[Account]
    error: Exception | None = None
    calls: list[tuple[int, int]] = field(default_factory=list)

    async def list_page(self, skip: int, limit: int) -> list[Account]:
        self.calls.append((skip, limit))
        if self.error is not None:
            raise self.error
        return list(self.rows)  # deliberately ignores skip/limit: the use case must not slice or filter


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


def _use_cases(rows: list[Account], error: Exception | None = None) -> tuple[AccountUseCases, list[FakeUnitOfWork]]:
    made: list[FakeUnitOfWork] = []

    def factory() -> FakeUnitOfWork:
        made.append(FakeUnitOfWork(FakeRepository(rows, error)))
        return made[-1]

    return AccountUseCases(factory, SimpleNamespace(), SimpleNamespace()), made  # listing never uses credentials


@pytest.mark.asyncio
async def test_list_accounts_maps_rows_to_views_without_filtering_or_reordering() -> None:
    rows = [_account(3), _account(1, deleted=True), _account(2)]  # unsorted, one deleted: legacy shows all, as returned
    use_cases, made = _use_cases(rows)

    views = await use_cases.list_accounts(ListAccounts())

    assert views == [AccountView(id=a.id, username=a.username, email=a.email, created_at=a.created_at, updated_at=a.updated_at, deleted_at=a.deleted_at) for a in rows]
    assert all(isinstance(v, AccountView) for v in views)
    assert made[0].accounts.calls == [(0, 100)]


@pytest.mark.asyncio
async def test_list_accounts_passes_paging_through_unvalidated_and_returns_empty_list() -> None:
    use_cases, made = _use_cases([])
    assert await use_cases.list_accounts(ListAccounts(skip=-5, limit=-1)) == []  # empty is a list; 404 mapping is ACC-02
    assert made[0].accounts.calls == [(-5, -1)]  # negative values reach the DB like legacy


@pytest.mark.asyncio
async def test_read_unit_of_work_is_fresh_per_call_never_committed_and_always_exited() -> None:
    use_cases, made = _use_cases([_account(1)])
    await use_cases.list_accounts(ListAccounts())
    await use_cases.list_accounts(ListAccounts(skip=1, limit=1))
    assert len(made) == 2 and made[0] is not made[1]
    assert [(u.entered, u.exited, u.commits) for u in made] == [(1, [None], 0), (1, [None], 0)]


@pytest.mark.asyncio
async def test_storage_failure_propagates_typed_returns_nothing_and_exits_unit_of_work() -> None:
    use_cases, made = _use_cases([_account(1)], error=AccountReadError())
    with pytest.raises(AccountReadError):
        await use_cases.list_accounts(ListAccounts())
    assert made[0].exited == [AccountReadError] and made[0].commits == 0


# --------------------------------------------------------------------------- SQL adapter on PostgreSQL


@dataclass
class Probe:
    """Engine-level evidence collected while the SQL adapter runs."""

    engine: object
    sessions: list = field(default_factory=list)
    statements: list[str] = field(default_factory=list)
    commits: int = 0

    def idle(self) -> bool:
        return self.engine.pool.checkedout() == 0 and not any(s.in_transaction() for s in self.sessions)


@pytest_asyncio.fixture
async def probe(db, target) -> AsyncGenerator[Probe]:
    """Session factory built by the app's own ``connect_to_db`` (same engine/sessionmaker settings as the legacy pool)."""
    import logging

    from app.database.events import connect_to_db

    application = FastAPI()
    await connect_to_db(application, SimpleNamespace(db_url=target.async_url))  # echo=True is switched off below
    pool_factory = application.state.pool
    engine = pool_factory.kw["bind"]
    engine.sync_engine.echo = False
    sql_logger = logging.getLogger("sqlalchemy.engine")
    old_level = sql_logger.level
    sql_logger.setLevel(logging.WARNING)

    result = Probe(engine)

    def counting_factory():
        session = pool_factory()
        result.sessions.append(session)
        return session

    result.factory = counting_factory  # type: ignore[attr-defined]
    event.listen(engine.sync_engine, "commit", lambda conn: setattr(result, "commits", result.commits + 1))
    event.listen(engine.sync_engine, "before_cursor_execute", lambda conn, cur, stmt, *a: result.statements.append(stmt))
    try:
        yield result
    finally:
        for session in result.sessions:  # a leaking adapter must fail its own test, not block the next reset
            await session.close()
        sql_logger.setLevel(old_level)
        await engine.dispose()


def _seed(engine) -> None:
    """Synthetic rows only: out-of-order values, one soft-deleted row, one row with updated_at set by the DB trigger."""
    with engine.begin() as conn:
        for name in ("zed", "amy", "kim", "bob", "lee"):
            conn.execute(
                text("INSERT INTO users (username, email, salt, hashed_password) VALUES (:u, :e, 'synthetic-salt', 'synthetic-hash')"),
                {"u": name, "e": f"{name}@example.test"},
            )
        conn.execute(text("UPDATE users SET deleted_at = now() WHERE username = 'kim'"))
        conn.execute(text("UPDATE users SET email = 'amy2@example.test' WHERE username = 'amy'"))


def _use_cases_from_session_factory(session_factory) -> AccountUseCases:
    from app.composition import build_account_use_cases

    return build_account_use_cases(session_factory, "synthetic-key")


def _as_tuple(row) -> tuple:
    return (row.id, row.username, row.email, row.created_at, row.updated_at, row.deleted_at)


@pytest.mark.asyncio
@pytest.mark.parametrize("skip,limit,count", [(0, 100, 5), (0, 2, 2), (1, 2, 2), (3, 100, 2), (10, 5, 0), (0, 0, 0)])
async def test_sql_list_returns_a_page_of_public_views(db, probe: Probe, skip: int, limit: int, count: int) -> None:
    _seed(db)
    with db.connect() as conn:
        stored = set(conn.execute(text("SELECT id, username, email, created_at, updated_at, deleted_at FROM users")).all())

    views = await _use_cases_from_session_factory(probe.factory).list_accounts(ListAccounts(skip=skip, limit=limit))

    # Pagination has no ordering contract; compare values, not positions.
    returned = {_as_tuple(v) for v in views}
    assert len(views) == len(returned) == count
    assert returned <= stored
    assert all(isinstance(v, AccountView) for v in views)
    assert probe.idle()


@pytest.mark.asyncio
async def test_sql_query_reads_public_columns_only_without_filter_order_or_commit(db, probe: Probe) -> None:
    _seed(db)
    views = await _use_cases_from_session_factory(probe.factory).list_accounts(ListAccounts())

    assert len(views) == 5 and any(v.deleted_at is not None for v in views)  # deleted row stays visible
    select_sql = [s for s in probe.statements if s.lstrip().upper().startswith("SELECT") and "FROM users" in s]
    assert len(select_sql) == 1
    sql = select_sql[0].lower()
    assert "salt" not in sql and "hashed_password" not in sql  # credentials are never read
    assert "order by" not in sql and "where" not in sql and "join" not in sql
    assert probe.commits == 0 and probe.idle()
    assert len(probe.sessions) == 1


@pytest.mark.asyncio
@pytest.mark.parametrize("skip,limit", [(-1, 10), (0, -1)])
async def test_negative_paging_keeps_the_legacy_error_category_and_cleans_up(db, probe: Probe, skip: int, limit: int) -> None:
    from sqlalchemy.exc import DatabaseError, DBAPIError

    _seed(db)
    use_cases = _use_cases_from_session_factory(probe.factory)
    with pytest.raises(DBAPIError) as info:
        await use_cases.list_accounts(ListAccounts(skip=skip, limit=limit))
    assert not isinstance(info.value, DatabaseError)  # this must not take the sanitized DB 500 path
    assert probe.commits == 0 and probe.idle()  # session rolled back and released on the error path

    assert len(await use_cases.list_accounts(ListAccounts())) == 5  # pool and adapter are usable afterwards
    assert probe.idle()


@pytest.mark.asyncio
async def test_database_error_becomes_a_sanitized_typed_error_and_is_cleaned_up(db, target) -> None:
    """A real ``DatabaseError`` (ProgrammingError: ``users`` is not visible on this search_path); no DDL involved."""
    from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
    from sqlalchemy.orm import sessionmaker
    from sqlalchemy.pool import NullPool

    _seed(db)
    engine = create_async_engine(target.async_url, poolclass=NullPool, connect_args={"server_settings": {"search_path": "pg_catalog"}})
    sessions: list[AsyncSession] = []

    def factory() -> AsyncSession:
        sessions.append(sessionmaker(bind=engine, class_=AsyncSession, expire_on_commit=False)())
        return sessions[-1]

    try:
        with pytest.raises(AccountReadError) as info:
            await _use_cases_from_session_factory(factory).list_accounts(ListAccounts(skip=0, limit=10))
    finally:
        await engine.dispose()

    err = info.value
    assert (err.code, err.reason) == ("database_error", "Database error")
    shown = f"{err!s} {err!r} {err.args}".lower()
    for leaked in ("select", "offset", "limit", "users", "asyncpg", "sqlalchemy", "127.0.0.1", "parameters", "does not exist"):
        assert leaked not in shown, leaked  # no SQL, driver or parameter text
    assert err.__cause__ is None and err.__context__ is None  # the driver exception (SQL + parameters) is not chained
    assert len(sessions) == 1 and not sessions[0].in_transaction()


@pytest.mark.asyncio
async def test_sql_unit_of_work_closes_its_session_on_exit_and_is_never_shared(probe: Probe) -> None:
    from app.modules.accounts.infrastructure.persistence import SqlAlchemyAccountUnitOfWork

    uow = SqlAlchemyAccountUnitOfWork(probe.factory)
    async with uow:
        assert probe.sessions and await uow.accounts.list_page(0, 1) == []
        assert probe.sessions[0].in_transaction()  # the read opened a transaction ...
    assert not probe.sessions[0].in_transaction() and probe.engine.pool.checkedout() == 0  # ... which exit rolled back and released
    assert probe.commits == 0

    use_cases = _use_cases_from_session_factory(probe.factory)
    await use_cases.list_accounts(ListAccounts())
    await use_cases.list_accounts(ListAccounts())
    assert len(probe.sessions) == 3 and len({id(s) for s in probe.sessions}) == 3  # new session each call


# --------------------------------------------------------------------------- import contracts


LINT = Path(sys.executable).parent / "lint-imports"
DOMAIN_CONTRACT = "accounts domain is pure and inward-only"
APPLICATION_CONTRACT = "accounts application is framework-free and inward-only"
INFRASTRUCTURE_CONTRACT = "accounts infrastructure has no HTTP or legacy business imports"
MODULES_CONTRACT = "modules never import the composition root or the app entry point"
PRESENTATION_CONTRACT = "accounts presentation reaches data only through application"
PRESENTATION_DOMAIN_CONTRACT = "accounts presentation does not import domain entities directly"
HTTP_CONTRACT = "legacy HTTP does not assemble account persistence"
ACC = "app/modules/accounts"


def _lint(cwd: Path) -> subprocess.CompletedProcess[str]:
    env = {"PATH": os.environ.get("PATH", ""), "HOME": os.environ.get("HOME", ""), "NO_COLOR": "1"}  # no DB or app settings reach the linter
    result = subprocess.run([str(LINT), "--no-cache"], cwd=cwd, env=env, capture_output=True, text=True, timeout=120, check=False)
    result.stdout = re.sub(r"\x1b\[[0-9;]*m", "", result.stdout)  # the linter may colorize regardless of NO_COLOR
    return result


def _isolated_copy(tmp_path: Path) -> Path:
    root = tmp_path / "copy"
    root.mkdir()
    shutil.copytree(REPO_ROOT / "app", root / "app", ignore=shutil.ignore_patterns("static", "__pycache__"))
    shutil.copy(REPO_ROOT / "pyproject.toml", root / "pyproject.toml")
    return root


def test_import_contracts_pass_on_the_repository_without_a_database() -> None:
    result = _lint(REPO_ROOT)
    assert result.returncode == 0, result.stdout + result.stderr
    for name in (
        DOMAIN_CONTRACT,
        APPLICATION_CONTRACT,
        INFRASTRUCTURE_CONTRACT,
        MODULES_CONTRACT,
        PRESENTATION_CONTRACT,
        PRESENTATION_DOMAIN_CONTRACT,
        HTTP_CONTRACT,
    ):
        assert f"{name} KEPT" in result.stdout


def test_import_contracts_pass_on_an_untouched_isolated_copy(tmp_path: Path) -> None:
    result = _lint(_isolated_copy(tmp_path))
    assert result.returncode == 0, result.stdout + result.stderr


@pytest.mark.parametrize(
    "contract,target,line",
    [
        pytest.param(DOMAIN_CONTRACT, f"{ACC}/domain/model.py", "import sqlalchemy", id="domain-sqlalchemy"),
        pytest.param(DOMAIN_CONTRACT, f"{ACC}/domain/model.py", "from fastapi import FastAPI", id="domain-fastapi"),
        pytest.param(DOMAIN_CONTRACT, f"{ACC}/domain/model.py", "import pydantic", id="domain-pydantic"),
        pytest.param(DOMAIN_CONTRACT, f"{ACC}/domain/model.py", "from app.modules.accounts.application import dto", id="domain-imports-application"),
        pytest.param(DOMAIN_CONTRACT, f"{ACC}/domain/model.py", "from app.modules.accounts.infrastructure import persistence", id="domain-imports-infrastructure"),
        pytest.param(DOMAIN_CONTRACT, f"{ACC}/domain/model.py", "from app.models import user", id="domain-legacy-orm"),
        pytest.param(DOMAIN_CONTRACT, f"{ACC}/domain/model.py", "from app.core import settings", id="domain-global-settings"),
        pytest.param(APPLICATION_CONTRACT, f"{ACC}/application/use_cases.py", "import sqlalchemy.ext.asyncio", id="application-sqlalchemy"),
        pytest.param(APPLICATION_CONTRACT, f"{ACC}/application/use_cases.py", "from fastapi import Depends", id="application-fastapi"),
        pytest.param(APPLICATION_CONTRACT, f"{ACC}/application/dto.py", "import pydantic", id="application-pydantic"),
        pytest.param(DOMAIN_CONTRACT, f"{ACC}/domain/model.py", "import jose", id="domain-jose"),
        pytest.param(APPLICATION_CONTRACT, f"{ACC}/application/use_cases.py", "import jose", id="application-jose"),
        pytest.param(PRESENTATION_CONTRACT, f"{ACC}/presentation/v1/auth.py", "import jose", id="presentation-jose"),
        pytest.param(APPLICATION_CONTRACT, f"{ACC}/application/use_cases.py", "from app.modules.accounts.infrastructure import persistence", id="application-imports-adapter"),
        pytest.param(APPLICATION_CONTRACT, f"{ACC}/application/use_cases.py", "from app.api.v1 import users", id="application-legacy-api"),
        pytest.param(APPLICATION_CONTRACT, f"{ACC}/application/use_cases.py", "from app.services import users", id="application-legacy-service"),
        pytest.param(APPLICATION_CONTRACT, f"{ACC}/application/ports.py", "from app.core import settings", id="application-global-settings"),
        pytest.param(INFRASTRUCTURE_CONTRACT, f"{ACC}/infrastructure/persistence.py", "from fastapi import HTTPException", id="infrastructure-fastapi"),
        pytest.param(INFRASTRUCTURE_CONTRACT, f"{ACC}/infrastructure/persistence.py", "from app.api.v1 import users", id="infrastructure-routes"),
        pytest.param(INFRASTRUCTURE_CONTRACT, f"{ACC}/infrastructure/persistence.py", "from app.services import users", id="infrastructure-legacy-service"),
        pytest.param(INFRASTRUCTURE_CONTRACT, f"{ACC}/infrastructure/persistence.py", "from app.models import user", id="infrastructure-legacy-orm"),
        pytest.param(MODULES_CONTRACT, f"{ACC}/infrastructure/persistence.py", "from app import composition", id="module-imports-composition"),
        pytest.param(MODULES_CONTRACT, f"{ACC}/application/dto.py", "from app import main", id="module-imports-main"),
        pytest.param(APPLICATION_CONTRACT, f"{ACC}/application/use_cases.py", "from app.modules.accounts.presentation.v1 import users", id="application-imports-presentation"),
        pytest.param(PRESENTATION_CONTRACT, f"{ACC}/presentation/v1/users.py", "from app.modules.accounts.infrastructure import persistence", id="presentation-imports-adapter"),
        pytest.param(PRESENTATION_DOMAIN_CONTRACT, f"{ACC}/presentation/v1/users.py", "from app.modules.accounts.domain.model import Account", id="presentation-imports-domain"),
        pytest.param(HTTP_CONTRACT, "app/api/v1/__init__.py", "from app.modules.accounts.infrastructure import persistence", id="legacy-http-imports-adapter"),
    ],
)
def test_injected_boundary_violation_fails_the_import_contracts_in_an_isolated_copy(tmp_path: Path, contract: str, target: str, line: str) -> None:
    root = _isolated_copy(tmp_path)
    path = root / target
    path.write_text(path.read_text() + f"\n{line}\n")

    result = _lint(root)

    assert result.returncode != 0, result.stdout
    assert f"{contract} BROKEN" in result.stdout, result.stdout
    assert (REPO_ROOT / target).read_text() == path.read_text().removesuffix(f"\n{line}\n"), "the real tree must stay untouched"


def test_indirect_framework_import_through_a_helper_module_also_fails(tmp_path: Path) -> None:
    root = _isolated_copy(tmp_path)
    (root / ACC / "helper.py").write_text("import sqlalchemy\n")
    domain = root / ACC / "domain" / "model.py"
    domain.write_text(domain.read_text() + "\nfrom app.modules.accounts import helper\n")

    result = _lint(root)

    assert result.returncode != 0 and f"{DOMAIN_CONTRACT} BROKEN" in result.stdout, result.stdout
