"""No response carries an exception's own text (spec section 4).

Read from the source, not from a list: a broad `except` that raises
HTTPException with the exception in it, or builds a response field from its
message, is found wherever it is added. A narrow catch of our own exception,
naming the value a user got wrong, goes in EXPECTED.
"""

from __future__ import annotations

import ast
from pathlib import Path

API = Path(__file__).resolve().parents[2] / "server" / "api"
EXPECTED: set[tuple[str, str]] = set()    # (file under server/api, exception caught)
LOGGERS = {"log", "logger", "logging"}


def _handlers(root: Path):
    for path in sorted(root.rglob("*.py")):
        rel = path.relative_to(root).as_posix()
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.ExceptHandler) and node.name:
                caught = ast.unparse(node.type) if node.type else "BaseException"
                if (rel, caught) not in EXPECTED:
                    yield rel, node


def _is_log_call(node) -> bool:
    return (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
            and isinstance(node.func.value, ast.Name) and node.func.value.id in LOGGERS)


def _text_of(node, name: str) -> bool:
    """`{name}` in an f-string, or str(name) / repr(name): the exception's own message."""
    if isinstance(node, ast.FormattedValue):
        return isinstance(node.value, ast.Name) and node.value.id == name
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in ("str", "repr"):
        return any(isinstance(arg, ast.Name) and arg.id == name for arg in node.args)
    return False


def raises_with_text(root: Path) -> list[str]:
    found = []
    for rel, handler in _handlers(root):
        for node in ast.walk(handler):
            if (isinstance(node, ast.Raise) and isinstance(node.exc, ast.Call)
                    and getattr(node.exc.func, "id", getattr(node.exc.func, "attr", None)) == "HTTPException"
                    and any(isinstance(n, ast.Name) and n.id == handler.name
                            for n in ast.walk(node.exc))):
                found.append(f"{rel}:{node.lineno}")
    return found


def fields_with_text(root: Path) -> list[str]:
    found = []
    for rel, handler in _handlers(root):
        stack = list(handler.body)
        while stack:
            node = stack.pop()
            if isinstance(node, ast.Raise) or _is_log_call(node):
                continue          # raises: raises_with_text; a log line is not a response
            if _text_of(node, handler.name):
                found.append(f"{rel}:{node.lineno}")
            stack.extend(ast.iter_child_nodes(node))
    return found


def test_no_http_exception_carries_an_exceptions_own_text():
    assert raises_with_text(API) == []


def test_no_response_field_carries_an_exceptions_own_text():
    assert fields_with_text(API) == []


def test_the_guard_finds_what_it_is_looking_for(tmp_path):
    (tmp_path / "leaky.py").write_text(
        "from fastapi import HTTPException\n"
        "def route():\n"
        "    try:\n"
        "        pass\n"
        "    except Exception as exc:\n"
        "        reason = f'failed: {exc}'\n"
        "        raise HTTPException(status_code=500, detail=str(exc))\n")
    assert raises_with_text(tmp_path) == ["leaky.py:7"]
    assert fields_with_text(tmp_path) == ["leaky.py:6"]
