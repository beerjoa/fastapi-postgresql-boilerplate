from dataclasses import dataclass
from datetime import datetime

MAX_TITLE_LENGTH = 120


class InvalidTodoTitle(ValueError):
    """A title rule failed. Carries a fixed reason, not the input text."""


@dataclass(frozen=True, slots=True)
class TodoTitle:
    """A title trimmed of surrounding whitespace, 1-120 characters long."""

    value: str

    def __post_init__(self) -> None:
        trimmed = self.value.strip()
        if not 1 <= len(trimmed) <= MAX_TITLE_LENGTH:
            raise InvalidTodoTitle(f"Title must be 1-{MAX_TITLE_LENGTH} characters after trimming")
        if "\x00" in trimmed:
            raise InvalidTodoTitle("Title must not contain NUL characters")
        try:
            trimmed.encode("utf-8")
        except UnicodeEncodeError:
            raise InvalidTodoTitle("Title must be valid UTF-8") from None
        object.__setattr__(self, "value", trimmed)


@dataclass(slots=True)
class Todo:
    """A todo as the todos module sees it. ``id`` is ``None`` until the database assigns it; ``owner_id`` is fixed at creation."""

    id: int | None
    owner_id: int
    title: TodoTitle
    created_at: datetime
    completed_at: datetime | None = None

    def complete(self, at: datetime) -> bool:
        """Set the completion time on the first call only. Returns whether this call changed the todo."""
        if self.completed_at is not None:
            return False
        self.completed_at = at
        return True
