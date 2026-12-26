from datetime import UTC, datetime

from pydantic import BaseModel

from app.modules.todos.application.dto import TodoView
from app.schemas.message import Success


class CreateTodoBody(BaseModel):
    """Only the title is read. The owner comes from the authentication dependency, never from the body."""

    title: str


class TodoOut(BaseModel):
    id: int
    title: str
    created_at: datetime
    completed_at: datetime | None

    @classmethod
    def from_view(cls, view: TodoView) -> "TodoOut":
        return cls(
            id=view.id,
            title=view.title,
            created_at=view.created_at.astimezone(UTC),
            completed_at=view.completed_at.astimezone(UTC) if view.completed_at is not None else None,
        )


class TodoResponse(Success[TodoOut]):
    pass


class TodoListResponse(Success[list[TodoOut]]):
    pass


class TodoErrorResponse(BaseModel):
    detail: str
