"""TODO-01: import contracts for ``todos`` and the accounts/todos independence contract (ARCHITECTURE_RULES R2, R7).

Violations are injected into an isolated copy of ``app/`` and the real ``lint-imports`` must report the matching contract as BROKEN.
No database is involved. The helpers come from the accounts import-contract tests.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from tests.test_accounts_acc01 import REPO_ROOT, _isolated_copy, _lint

TODOS = "app/modules/todos"
ACC = "app/modules/accounts"

DOMAIN = "todos domain is pure and inward-only"
APPLICATION = "todos application is framework-free and inward-only"
INFRASTRUCTURE = "todos infrastructure has no HTTP or app database lifecycle imports"
PRESENTATION = "todos presentation reaches data only through application"
PRESENTATION_DOMAIN = "todos presentation does not import domain entities directly"
INDEPENDENCE = "accounts and todos are independent of each other, directly and transitively"
MODULES = "modules never import the composition root or the app entry point"
ALL_TODOS_CONTRACTS = (DOMAIN, APPLICATION, INFRASTRUCTURE, PRESENTATION, PRESENTATION_DOMAIN, INDEPENDENCE)


def _append(root: Path, relative: str, line: str) -> None:
    path = root / relative
    path.write_text(path.read_text() + f"\n{line}\n")


def _broken(root: Path) -> str:
    result = _lint(root)
    assert result.returncode != 0, result.stdout
    return result.stdout


def test_every_todos_package_is_a_real_package_so_the_linter_sees_all_of_it() -> None:
    directories = [REPO_ROOT / TODOS, *(p for p in (REPO_ROOT / TODOS).rglob("*") if p.is_dir() and p.name != "__pycache__")]
    assert len(directories) >= 6
    assert [d for d in directories if not (d / "__init__.py").exists()] == []


def test_todos_contracts_are_kept_on_the_repository() -> None:
    result = _lint(REPO_ROOT)
    assert result.returncode == 0, result.stdout + result.stderr
    for name in (*ALL_TODOS_CONTRACTS, MODULES):
        assert f"{name} KEPT" in result.stdout


def test_todos_contracts_are_kept_on_an_untouched_isolated_copy(tmp_path: Path) -> None:
    result = _lint(_isolated_copy(tmp_path))
    assert result.returncode == 0, result.stdout + result.stderr


@pytest.mark.parametrize(
    "contract,target,line",
    [
        pytest.param(DOMAIN, f"{TODOS}/domain/model.py", "import sqlalchemy", id="domain-sqlalchemy"),
        pytest.param(DOMAIN, f"{TODOS}/domain/model.py", "from fastapi import FastAPI", id="domain-fastapi"),
        pytest.param(DOMAIN, f"{TODOS}/domain/model.py", "import pydantic", id="domain-pydantic"),
        pytest.param(DOMAIN, f"{TODOS}/domain/model.py", "import jose", id="domain-jose"),
        pytest.param(DOMAIN, f"{TODOS}/domain/model.py", "from app.modules.todos.application import dto", id="domain-imports-application"),
        pytest.param(DOMAIN, f"{TODOS}/domain/model.py", "from app.modules.todos.infrastructure import persistence", id="domain-imports-infrastructure"),
        pytest.param(DOMAIN, f"{TODOS}/domain/model.py", "import app.schemas.message", id="domain-http-schema"),
        pytest.param(DOMAIN, f"{TODOS}/domain/model.py", "from app.core import settings", id="domain-global-settings"),
        pytest.param(APPLICATION, f"{TODOS}/application/use_cases.py", "import sqlalchemy.ext.asyncio", id="application-sqlalchemy"),
        pytest.param(APPLICATION, f"{TODOS}/application/use_cases.py", "from fastapi import Depends", id="application-fastapi"),
        pytest.param(APPLICATION, f"{TODOS}/application/dto.py", "import pydantic", id="application-pydantic"),
        pytest.param(APPLICATION, f"{TODOS}/application/use_cases.py", "import jose", id="application-jose"),
        pytest.param(APPLICATION, f"{TODOS}/application/use_cases.py", "from app.modules.todos.infrastructure import persistence", id="application-imports-adapter"),
        pytest.param(APPLICATION, f"{TODOS}/application/use_cases.py", "from app.modules.todos.presentation.v1 import router", id="application-imports-presentation"),
        pytest.param(APPLICATION, f"{TODOS}/application/use_cases.py", "import app.api.v1.router", id="application-legacy-api"),
        pytest.param(APPLICATION, f"{TODOS}/application/use_cases.py", "import app.database.events", id="application-db-lifecycle"),
        pytest.param(APPLICATION, f"{TODOS}/application/ports.py", "from app.core import settings", id="application-global-settings"),
        pytest.param(INFRASTRUCTURE, f"{TODOS}/infrastructure/persistence.py", "from fastapi import HTTPException", id="infrastructure-fastapi"),
        pytest.param(INFRASTRUCTURE, f"{TODOS}/infrastructure/persistence.py", "import app.api.v1.router", id="infrastructure-routes"),
        pytest.param(INFRASTRUCTURE, f"{TODOS}/infrastructure/persistence.py", "import app.database.events", id="infrastructure-db-lifecycle"),
        pytest.param(INFRASTRUCTURE, f"{TODOS}/infrastructure/persistence.py", "import app.schemas.message", id="infrastructure-http-schema"),
        pytest.param(INFRASTRUCTURE, f"{TODOS}/infrastructure/persistence.py", "from app.modules.todos.presentation.v1 import router", id="infrastructure-imports-presentation"),
        pytest.param(PRESENTATION, f"{TODOS}/presentation/v1/router.py", "from app.modules.todos.infrastructure import persistence", id="presentation-imports-adapter"),
        pytest.param(PRESENTATION, f"{TODOS}/presentation/v1/router.py", "import sqlalchemy", id="presentation-sqlalchemy"),
        pytest.param(PRESENTATION, f"{TODOS}/presentation/v1/router.py", "import jose", id="presentation-jose"),
        pytest.param(PRESENTATION, f"{TODOS}/presentation/v1/router.py", "import app.api.v1.router", id="presentation-legacy-api"),
        pytest.param(PRESENTATION, f"{TODOS}/presentation/v1/schemas.py", "import app.database.events", id="presentation-db-lifecycle"),
        pytest.param(PRESENTATION_DOMAIN, f"{TODOS}/presentation/v1/router.py", "from app.modules.todos.domain.model import Todo", id="presentation-imports-domain"),
        pytest.param(MODULES, f"{TODOS}/infrastructure/persistence.py", "from app import composition", id="module-imports-composition"),
        pytest.param(MODULES, f"{TODOS}/application/dto.py", "from app import main", id="module-imports-main"),
    ],
)
def test_injected_layer_violation_fails_the_matching_contract(tmp_path: Path, contract: str, target: str, line: str) -> None:
    root = _isolated_copy(tmp_path)
    _append(root, target, line)

    assert f"{contract} BROKEN" in _broken(root)
    assert line not in (REPO_ROOT / target).read_text(), "the real tree must stay untouched"


# --------------------------------------------------------------------------- independence of accounts and todos


@pytest.mark.parametrize(
    "target,line",
    [
        pytest.param(f"{TODOS}/domain/model.py", "from app.modules.accounts.domain import model", id="todos-domain-imports-accounts-domain"),
        pytest.param(f"{TODOS}/application/use_cases.py", "from app.modules.accounts import public", id="todos-application-imports-accounts-public"),
        pytest.param(f"{TODOS}/application/use_cases.py", "from app.modules.accounts.application.use_cases import AccountUseCases", id="todos-application-imports-account-use-cases"),
        pytest.param(f"{TODOS}/infrastructure/persistence.py", "from app.modules.accounts.infrastructure import persistence", id="todos-infrastructure-imports-account-adapter"),
        pytest.param(f"{TODOS}/presentation/v1/router.py", "import app.modules.accounts.presentation.v1.auth", id="todos-presentation-imports-account-routes"),
        pytest.param(f"{ACC}/domain/model.py", "from app.modules.todos.domain import model", id="accounts-domain-imports-todos-domain"),
        pytest.param(f"{ACC}/application/use_cases.py", "from app.modules.todos.application.use_cases import TodoUseCases", id="accounts-application-imports-todo-use-cases"),
        pytest.param(f"{ACC}/infrastructure/persistence.py", "from app.modules.todos.infrastructure import persistence", id="accounts-infrastructure-imports-todo-adapter"),
        pytest.param(f"{ACC}/presentation/v1/users.py", "from app.modules.todos.presentation.v1 import router", id="accounts-presentation-imports-todo-router"),
    ],
)
def test_a_direct_import_between_the_two_modules_breaks_independence(tmp_path: Path, target: str, line: str) -> None:
    root = _isolated_copy(tmp_path)
    _append(root, target, line)

    assert f"{INDEPENDENCE} BROKEN" in _broken(root)


@pytest.mark.parametrize(
    "importer,imported",
    [
        pytest.param(f"{TODOS}/application/use_cases.py", "app.modules.accounts.public", id="todos-through-a-neutral-module-to-accounts"),
        pytest.param(f"{ACC}/application/use_cases.py", "app.modules.todos.application.dto", id="accounts-through-a-neutral-module-to-todos"),
    ],
)
def test_an_indirect_import_through_a_helper_module_breaks_independence(tmp_path: Path, importer: str, imported: str) -> None:
    root = _isolated_copy(tmp_path)
    (root / "app" / "bridge.py").write_text(f"import {imported}\n")
    _append(root, importer, "from app import bridge")

    assert f"{INDEPENDENCE} BROKEN" in _broken(root)


def test_a_two_hop_chain_through_helper_modules_breaks_independence(tmp_path: Path) -> None:
    root = _isolated_copy(tmp_path)
    (root / "app" / "bridge_a.py").write_text("from app import bridge_b\n")
    (root / "app" / "bridge_b.py").write_text("import app.modules.accounts.public\n")
    _append(root, f"{TODOS}/domain/model.py", "from app import bridge_a")

    assert f"{INDEPENDENCE} BROKEN" in _broken(root)


def test_a_third_module_wiring_both_modules_does_not_break_independence(tmp_path: Path) -> None:
    """The composition root of TODO-03 imports both. Independence must not forbid that, only chains between the two modules."""
    root = _isolated_copy(tmp_path)
    (root / "app" / "wiring.py").write_text("import app.modules.accounts.public\nimport app.modules.todos.application.use_cases\n")

    result = _lint(root)

    assert result.returncode == 0, result.stdout
    assert f"{INDEPENDENCE} KEPT" in result.stdout
