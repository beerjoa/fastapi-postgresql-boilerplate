import logging

from pydantic import ConfigDict, PostgresDsn, SecretStr, field_validator

from app.core.settings.app import AppSettings


class ProdAppSettings(AppSettings):
    model_config = ConfigDict(hide_input_in_errors=True)

    # fastapi_kwargs
    debug: bool = False
    title: str = "Production FastAPI example application"

    # back-end app settings
    db_url: PostgresDsn = "postgresql+asyncpg://postgres:postgres@postgresql:5432/postgres"
    logging_level: int = logging.INFO

    @field_validator("secret_key")
    @classmethod
    def validate_signing_key(cls, key: SecretStr) -> SecretStr:
        if len(key.get_secret_value().strip().encode("utf-8")) < 32:
            raise ValueError("SECRET_KEY must contain at least 32 bytes after trimming in production")
        return key
