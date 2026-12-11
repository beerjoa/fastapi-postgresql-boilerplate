from types import TracebackType
from typing import Protocol, Self

from app.modules.todos.domain.model import Todo


class TodoReadError(Exception):
    """A database read failed. Carries no driver text, SQL or parameters; Presentation maps it to the HTTP error."""

    code = "database_error"
    reason = "Database error"

    def __init__(self) -> None:
        super().__init__(self.reason)


class TodoWriteError(Exception):
    """A database write or commit failed. Carries no driver text, SQL or parameters; Presentation maps it like a read failure."""

    code = "database_error"
    reason = "Database error"

    def __init__(self) -> None:
        super().__init__(self.reason)


class InvalidTitle(Exception):
    """The title broke the domain rule. Fixed reason: never carries the input."""

    reason = "Title must be 1-120 characters after trimming"

    def __init__(self) -> None:
        super().__init__(self.reason)


class TodoNotFound(Exception):
    """No todo with this id belongs to the owner. Missing and foreign rows are indistinguishable by design."""

    reason = "Todo not found"

    def __init__(self) -> None:
        super().__init__(self.reason)


class TodoRepository(Protocol):
    """Every query and write is scoped to the owner. Never commits."""

    async def add(self, todo: Todo) -> Todo:
        """Insert inside the open unit of work and return the stored todo with its id. Raises ``TodoWriteError`` on a database failure."""
        ...

    async def list_owned(self, owner_id: int, skip: int, limit: int) -> list[Todo]:
        """The owner's todos, newest id first. Raises ``TodoReadError`` on a database failure."""
        ...

    async def get_owned_for_update(self, owner_id: int, todo_id: int) -> Todo | None:
        """The owner's row locked until the unit of work ends, or ``None``. Raises ``TodoReadError`` on a database failure."""
        ...

    async def save_completion(self, todo: Todo) -> None:
        """Write the completion time of the locked owned row. Raises ``TodoWriteError`` on a database failure."""
        ...


class TodoUnitOfWork(Protocol):
    """One short-lived session per use case call; ``__aexit__`` always releases it."""

    @property
    def todos(self) -> TodoRepository: ...

    async def __aenter__(self) -> Self: ...

    async def __aexit__(self, exc_type: type[BaseException] | None, exc: BaseException | None, tb: TracebackType | None) -> None: ...

    async def commit(self) -> None:
        """Raises ``TodoWriteError`` on a database failure."""
        ...
