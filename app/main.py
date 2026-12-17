from pathlib import Path

from app.bootstrap import create_app
from app.utils.custom_logging import CustomizeLogger

app = create_app()
CustomizeLogger.make_logger(Path(__file__).with_name("logging_conf.json"))
