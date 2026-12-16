from collections.abc import Callable
from datetime import datetime

from app.modules.todos.application.dto import CreateTodo, ListTodos, TodoView
from app.modules.todos.application.ports import InvalidTitle, TodoNotFound, TodoUnitOfWork
from app.modules.todos.domain.model import InvalidTodoTitle, Todo, TodoTitle


def _view(todo: Todo) -> TodoView:
    assert todo.id is not None
    return TodoView(id=todo.id, title=todo.title.value, created_at=todo.created_at, completed_at=todo.completed_at)


class TodoUseCases:
    """``clock`` returns the current time as an aware UTC datetime; Domain never reads the system clock."""

    def __init__(self, unit_of_work: Callable[[], TodoUnitOfWork], clock: Callable[[], datetime]) -> None:
        self._unit_of_work = unit_of_work
        self._clock = clock

    async def create(self, owner_id: int, command: CreateTodo) -> TodoView:
        try:
            title = TodoTitle(command.title)
        except InvalidTodoTitle as error:
            raise InvalidTitle(str(error)) from None
        todo = Todo(id=None, owner_id=owner_id, title=title, created_at=self._clock())
        async with self._unit_of_work() as uow:
            result = _view(await uow.todos.add(todo))
            await uow.commit()
        return result

    async def list_owned(self, owner_id: int, query: ListTodos) -> list[TodoView]:
        async with self._unit_of_work() as uow:
            todos = await uow.todos.list_owned(owner_id, query.skip, query.limit)
        return [_view(t) for t in todos]

    async def complete(self, owner_id: int, todo_id: int) -> TodoView:
        """Lock the owner's row, then transition it. A repeated completion writes and commits nothing and keeps the first time."""
        async with self._unit_of_work() as uow:
            todo = await uow.todos.get_owned_for_update(owner_id, todo_id)
            if todo is None:
                raise TodoNotFound()
            if todo.complete(self._clock()):
                await uow.todos.save_completion(todo)
                result = _view(todo)
                await uow.commit()
            else:
                result = _view(todo)
        return result
