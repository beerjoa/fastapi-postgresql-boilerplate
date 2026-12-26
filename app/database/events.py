from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine

from app.core.settings.app import AppSettings


def create_engine(settings: AppSettings) -> AsyncEngine:
    return create_async_engine(url=str(settings.db_url), pool_size=50, max_overflow=0, echo=False, hide_parameters=True, future=True)
