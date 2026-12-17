from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.composition import build_account_use_cases, build_todo_use_cases
from app.core.settings.app import AppSettings
from app.database.events import create_engine


@asynccontextmanager
async def app_lifespan(app: FastAPI, *, settings: AppSettings) -> AsyncGenerator[None]:
    engine = create_engine(settings)
    try:
        session_factory = async_sessionmaker(engine, expire_on_commit=False, autoflush=True)
        app.state.account_use_cases = build_account_use_cases(session_factory, settings.secret_key.get_secret_value())
        app.state.todo_use_cases = build_todo_use_cases(session_factory)
        app.state.engine = engine
        yield
    finally:
        await engine.dispose()
