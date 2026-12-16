import json
import os
import subprocess
import sys
from pathlib import Path


def test_default_file_log_is_under_project_root(tmp_path):
    source_root = Path(__file__).resolve().parents[1]
    config_path = tmp_path / "project" / "app" / "logging_conf.json"
    config_path.parent.mkdir(parents=True)
    config = (source_root / "app" / "logging_conf.json").read_text()
    assert not Path(json.loads(config)["logger"]["path"]).is_absolute(), (
        "The default log directory must be relative to the project root"
    )
    config_path.write_text(config)

    subprocess.run(
        [
            sys.executable,
            "-c",
            "from pathlib import Path; "
            "from app.utils.custom_logging import CustomizeLogger; "
            "CustomizeLogger.make_logger(Path('project/app/logging_conf.json')).remove()",
        ],
        cwd=tmp_path,
        env={**os.environ, "PYTHONPATH": str(source_root)},
        check=True,
    )

    assert (tmp_path / "project" / "logs" / "access.log").is_file()
