import subprocess
import sys
from pathlib import Path

import pytest


def run_in_environment(workdir: Path, app_env: str, key: str | None, statement: str) -> subprocess.CompletedProcess[str]:
    env = {"APP_ENV": app_env, "PYTHONPATH": str(Path(__file__).resolve().parents[1])}
    if key is not None:
        env["SECRET_KEY"] = key
    return subprocess.run(
        [sys.executable, "-c", statement],
        cwd=workdir,
        env=env,
        capture_output=True,
        text=True,
        timeout=10,
        check=False,
    )


@pytest.mark.parametrize("key", [None, "", " " * 32, "synthetic-short-key"], ids=["missing", "empty", "blank", "short"])
def test_production_rejects_missing_or_short_key_without_exposing_it(tmp_path, key) -> None:
    result = run_in_environment(tmp_path, "prod", key, "import app.main")
    assert result.returncode != 0
    assert "secret_key" in result.stderr
    assert ("Field required" if key is None else "SECRET_KEY must contain at least 32 bytes") in result.stderr
    assert "input_value" not in result.stderr
    if key and key.strip():
        assert key not in result.stdout and key not in result.stderr


def test_importing_bootstrap_does_not_load_settings_or_configure_logging(tmp_path) -> None:
    result = run_in_environment(
        tmp_path,
        "prod",
        None,
        """
import sys
from unittest.mock import patch

with patch('app.utils.custom_logging.CustomizeLogger.make_logger', side_effect=AssertionError('logging configured on import')):
    import app.bootstrap

assert 'app.main' not in sys.modules
""",
    )
    assert result.returncode == 0, result.stderr
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize(("app_env", "key"), [("prod", "synthetic-" + "k" * 32), ("dev", None), ("test", None)])
def test_valid_production_key_and_development_defaults_load(tmp_path, app_env, key) -> None:
    result = run_in_environment(tmp_path, app_env, key, "from app.core.config import get_app_settings; assert get_app_settings().secret_key.get_secret_value()")
    assert result.returncode == 0, result.stderr
