from collections.abc import Awaitable, Callable

from fastapi import APIRouter, Depends, HTTPException, Path, Query, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.routing import APIRoute
from starlette.status import (
    HTTP_200_OK,
    HTTP_201_CREATED,
    HTTP_401_UNAUTHORIZED,
    HTTP_404_NOT_FOUND,
    HTTP_422_UNPROCESSABLE_ENTITY,
    HTTP_500_INTERNAL_SERVER_ERROR,
)

from app.modules.todos.application.dto import CreateTodo, ListTodos
from app.modules.todos.application.ports import InvalidTitle, TodoNotFound, TodoReadError, TodoWriteError
from app.modules.todos.application.use_cases import TodoUseCases
from app.modules.todos.presentation.v1.schemas import CreateTodoBody, TodoErrorResponse, TodoListResponse, TodoOut, TodoResponse

_AUTH_ERROR = {"model": TodoErrorResponse, "description": "Authentication failed (raised by the injected owner dependency)"}
_DATABASE_ERROR = {"model": TodoErrorResponse, "description": "Database error"}


def _database_error(error: TodoReadError | TodoWriteError) -> HTTPException:
    return HTTPException(status_code=HTTP_500_INTERNAL_SERVER_ERROR, detail=error.reason)


class _TodoValidationRoute(APIRoute):
    def get_route_handler(self) -> Callable[[Request], Awaitable[Response]]:
        route_handler = super().get_route_handler()

        async def handler(request: Request) -> Response:
            try:
                return await route_handler(request)
            except RequestValidationError as exc:
                detail = [{"type": error["type"], "loc": error["loc"], "msg": error["msg"]} for error in exc.errors()]
                return JSONResponse({"detail": detail}, status_code=HTTP_422_UNPROCESSABLE_ENTITY)

        return handler


def create_router(
    get_todos: Callable[[Request], TodoUseCases],
    current_owner_id: Callable[..., Awaitable[int]],
) -> APIRouter:
    """Router that ``app.api.v1`` mounts once at ``/todos`` under the API prefix (``/api/v1/todos``).

    ``current_owner_id`` authenticates and returns the owner's id. Its failures (401 or anything else) are not caught or remapped here.
    FastAPI parses JSON before resolving dependencies. After parsing, the owner dependency runs before route parameter validation.
    """
    router = APIRouter(route_class=_TodoValidationRoute)

    @router.post(
        "",
        status_code=HTTP_201_CREATED,
        response_model=TodoResponse,
        responses={HTTP_401_UNAUTHORIZED: _AUTH_ERROR, HTTP_500_INTERNAL_SERVER_ERROR: _DATABASE_ERROR},
        name="todos:create",
    )
    async def create_todo(
        body: CreateTodoBody,
        owner_id: int = Depends(current_owner_id),
        todos: TodoUseCases = Depends(get_todos),
    ) -> TodoResponse:
        try:
            todo = await todos.create(owner_id, CreateTodo(title=body.title))
        except InvalidTitle as error:
            # The FastAPI validation shape, without the rejected input.
            raise HTTPException(status_code=HTTP_422_UNPROCESSABLE_ENTITY, detail=[{"type": "value_error", "loc": ["body", "title"], "msg": error.reason}]) from None
        except (TodoReadError, TodoWriteError) as error:
            raise _database_error(error) from None
        return TodoResponse(message="Todo created.", data=TodoOut.from_view(todo))

    @router.get(
        "",
        status_code=HTTP_200_OK,
        response_model=TodoListResponse,
        responses={HTTP_401_UNAUTHORIZED: _AUTH_ERROR, HTTP_500_INTERNAL_SERVER_ERROR: _DATABASE_ERROR},
        name="todos:list",
    )
    async def list_todos(
        skip: int = Query(0, ge=0),
        limit: int = Query(50, ge=1, le=100),
        owner_id: int = Depends(current_owner_id),
        todos: TodoUseCases = Depends(get_todos),
    ) -> TodoListResponse:
        try:
            found = await todos.list_owned(owner_id, ListTodos(skip=skip, limit=limit))
        except (TodoReadError, TodoWriteError) as error:
            raise _database_error(error) from None
        return TodoListResponse(message="Todos listed.", data=[TodoOut.from_view(t) for t in found])

    @router.post(
        "/{todo_id}/complete",
        status_code=HTTP_200_OK,
        response_model=TodoResponse,
        responses={HTTP_401_UNAUTHORIZED: _AUTH_ERROR, HTTP_404_NOT_FOUND: {"model": TodoErrorResponse}, HTTP_500_INTERNAL_SERVER_ERROR: _DATABASE_ERROR},
        name="todos:complete",
    )
    async def complete_todo(
        todo_id: int = Path(..., gt=0),
        owner_id: int = Depends(current_owner_id),
        todos: TodoUseCases = Depends(get_todos),
    ) -> TodoResponse:
        try:
            todo = await todos.complete(owner_id, todo_id)
        except TodoNotFound as error:
            raise HTTPException(status_code=HTTP_404_NOT_FOUND, detail=error.reason) from None
        except (TodoReadError, TodoWriteError) as error:
            raise _database_error(error) from None
        return TodoResponse(message="Todo completed.", data=TodoOut.from_view(todo))

    return router
