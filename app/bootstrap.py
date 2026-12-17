from copy import deepcopy
from pathlib import Path

from asgi_correlation_id import CorrelationIdMiddleware
from fastapi import FastAPI
from fastapi.exceptions import HTTPException, RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.openapi.docs import (
    get_redoc_html,
    get_swagger_ui_html,
    get_swagger_ui_oauth2_redirect_html,
)
from starlette.staticfiles import StaticFiles

from app.api.v1.router import create_api_router
from app.core.config import get_app_settings
from app.core.events import create_start_app_handler, create_stop_app_handler
from app.core.settings.app import AppSettings
from app.utils import (
    AppExceptionCase,
    app_exception_handler,
    http_exception_handler,
    request_validation_exception_handler,
)


def create_app(settings: AppSettings | None = None) -> FastAPI:
    settings = deepcopy(get_app_settings() if settings is None else settings)
    app = FastAPI(**settings.fastapi_kwargs)

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.allowed_hosts,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.add_middleware(CorrelationIdMiddleware)
    app.include_router(create_api_router(settings), prefix=settings.api_v1_prefix)
    app.mount("/static", StaticFiles(directory=Path(__file__).with_name("static")))

    @app.get("/docs", include_in_schema=False)
    async def custom_swagger_ui_html():
        return get_swagger_ui_html(
            openapi_url=app.openapi_url,
            title=app.title + " - Swagger UI custom",
            oauth2_redirect_url=app.swagger_ui_oauth2_redirect_url,
            swagger_js_url=f"{settings.openapi_prefix}/static/swagger-ui-bundle.js",
            swagger_css_url=f"{settings.openapi_prefix}/static/swagger-ui.css",
        )

    @app.get(app.swagger_ui_oauth2_redirect_url, include_in_schema=False)
    async def swagger_ui_redirect():
        return get_swagger_ui_oauth2_redirect_html()

    @app.get("/redoc", include_in_schema=False)
    async def redoc_html():
        return get_redoc_html(
            openapi_url=app.openapi_url,
            title=app.title + " - ReDoc",
            redoc_js_url=f"{settings.openapi_prefix}/static/redoc.standalone.js",
        )

    app.add_exception_handler(HTTPException, http_exception_handler)
    app.add_exception_handler(RequestValidationError, request_validation_exception_handler)
    app.add_exception_handler(AppExceptionCase, app_exception_handler)
    app.add_event_handler("startup", create_start_app_handler(app, settings))
    app.add_event_handler("shutdown", create_stop_app_handler(app))
    return app
