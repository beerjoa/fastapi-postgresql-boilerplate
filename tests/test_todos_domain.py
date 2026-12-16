"""TODO-01: pure ``todos`` domain. No database, no web."""

from __future__ import annotations

from dataclasses import FrozenInstanceError
from datetime import UTC, datetime, timedelta

import pytest

from app.modules.todos.domain.model import InvalidTodoTitle, Todo, TodoTitle

T0 = datetime(2024, 1, 2, 3, 4, 5, tzinfo=UTC)
T1 = T0 + timedelta(hours=1)


def _todo(**overrides) -> Todo:
    values = {"id": 1, "owner_id": 7, "title": TodoTitle("write tests"), "created_at": T0, "completed_at": None}
    return Todo(**{**values, **overrides})


@pytest.mark.parametrize("raw", ["", " ", "   ", "\t\n", "　"])
def test_title_rejects_empty_and_whitespace_only(raw: str) -> None:
    with pytest.raises(InvalidTodoTitle):
        TodoTitle(raw)


@pytest.mark.parametrize("raw,expected", [("a", "a"), ("  padded \n", "padded"), ("inner  space", "inner  space"), ("　한글　", "한글")])
def test_title_is_trimmed(raw: str, expected: str) -> None:
    assert TodoTitle(raw).value == expected


def test_title_length_limit_is_120_characters_after_trimming() -> None:
    assert TodoTitle("x" * 120).value == "x" * 120
    assert TodoTitle("  " + "x" * 120 + "  ").value == "x" * 120  # padding does not count
    with pytest.raises(InvalidTodoTitle):
        TodoTitle("x" * 121)
    assert TodoTitle("가" * 120).value == "가" * 120  # characters, not bytes


@pytest.mark.parametrize("raw", ["\x00", "\x00start", "mid\x00dle", "end\x00", "가" * 119 + "\x00"])
def test_title_rejects_nul_without_echoing_the_input(raw: str) -> None:
    with pytest.raises(InvalidTodoTitle) as raised:
        TodoTitle(raw)
    assert str(raised.value) == "Title must not contain NUL characters"


@pytest.mark.parametrize("raw", ["\ud800", "title\udfff"])
def test_title_rejects_text_that_cannot_be_encoded_as_utf8(raw: str) -> None:
    with pytest.raises(InvalidTodoTitle, match="^Title must be valid UTF-8$"):
        TodoTitle(raw)


def test_title_accepts_non_bmp_unicode() -> None:
    assert TodoTitle("  한글 \U0001f680  ").value == "한글 \U0001f680"


def test_invalid_title_error_never_echoes_the_input() -> None:
    with pytest.raises(InvalidTodoTitle) as raised:
        TodoTitle("s3cret-" + "x" * 130)
    assert "s3cret" not in str(raised.value)


def test_title_is_an_immutable_value() -> None:
    title = TodoTitle(" a ")
    assert title == TodoTitle("a") and hash(title) == hash(TodoTitle("a"))
    with pytest.raises(FrozenInstanceError):
        title.value = "b"  # type: ignore[misc]


def test_first_completion_sets_the_time_and_reports_the_transition() -> None:
    todo = _todo()
    assert todo.complete(T1) is True
    assert todo.completed_at == T1


def test_repeated_completion_keeps_the_first_time_and_reports_no_transition() -> None:
    todo = _todo()
    todo.complete(T1)
    assert todo.complete(T1 + timedelta(days=1)) is False
    assert todo.completed_at == T1


def test_an_already_completed_todo_is_not_transitioned() -> None:
    todo = _todo(completed_at=T0)
    assert todo.complete(T1) is False
    assert todo.completed_at == T0


def test_owner_and_creation_are_fixed_by_completion() -> None:
    todo = _todo()
    todo.complete(T1)
    assert (todo.id, todo.owner_id, todo.title, todo.created_at) == (1, 7, TodoTitle("write tests"), T0)
