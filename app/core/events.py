from collections.abc import Callable

from fastapi import FastAPI

from app.composition import build_account_use_cases, build_todo_use_cases
from app.core.settings.app import AppSettings
from app.database.events import close_db_connection, connect_to_db


def create_start_app_handler(app: FastAPI, settings: AppSettings) -> Callable:
    async def start_app() -> None:
        await connect_to_db(app, settings)
        app.state.account_use_cases = build_account_use_cases(app.state.pool, str(settings.secret_key.get_secret_value()))
        app.state.todo_use_cases = build_todo_use_cases(app.state.pool)

    return start_app


def create_stop_app_handler(app):
    async def stop_app():
        await close_db_connection(app)

    return stop_app
