from dataclasses import dataclass
from datetime import datetime


@dataclass(frozen=True, slots=True)
class CreateTodo:
    title: str


@dataclass(frozen=True, slots=True)
class ListTodos:
    skip: int = 0
    limit: int = 50


@dataclass(frozen=True, slots=True)
class TodoView:
    """Public todo fields only. The owner is never exposed."""

    id: int
    title: str
    created_at: datetime
    completed_at: datetime | None
