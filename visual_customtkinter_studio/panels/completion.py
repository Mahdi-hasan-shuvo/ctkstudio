"""Lightweight code-intelligence helpers for the editor (no external deps).

Pure functions so they can be unit-tested: completion candidates, function/
class detection (``ast``), and a syntax-error probe. The editor wires these to
a popup, a jump menu, and an error indicator.
"""
from __future__ import annotations

import ast
import builtins
import keyword

_BUILTINS = [b for b in dir(builtins) if not b.startswith("_")]

SNIPPETS = {
    "Event handler": "def on_click(self):\n    print('clicked')\n",
    "File-processing loop": (
        "def process_files(self):\n"
        "    for path in self.selected_files:\n"
        "        print('processing', path)\n"
    ),
    "Read entry value": "def read_value(self):\n    value = self.entry_1.get()\n    print(value)\n",
    "setup() startup": "def setup(self):\n    # runs once after the UI is built\n    pass\n",
}


def current_word(text_before_cursor: str) -> str:
    """The identifier fragment immediately left of the cursor."""
    i = len(text_before_cursor)
    while i > 0 and (text_before_cursor[i - 1].isalnum() or text_before_cursor[i - 1] == "_"):
        i -= 1
    return text_before_cursor[i:]


def after_self_dot(text_before_cursor: str) -> bool:
    """True when the cursor is completing ``self.<word>``."""
    word = current_word(text_before_cursor)
    head = text_before_cursor[: len(text_before_cursor) - len(word)]
    return head.rstrip().endswith("self.") or head.endswith("self.")


def completions(prefix: str, widget_names=(), code_names=(), self_context=False):
    """Candidates that start with ``prefix`` (prefix excluded from results)."""
    if self_context:
        pool = set(widget_names) | set(code_names)
    else:
        pool = set(keyword.kwlist) | set(_BUILTINS) | set(widget_names) | set(code_names)
    out = sorted(w for w in pool if w.startswith(prefix) and w != prefix)
    return out


def list_defs(code: str):
    """Return [(name, lineno), …] for top-level and nested defs/classes."""
    try:
        tree = ast.parse(code)
    except SyntaxError:
        return []
    out = []
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            out.append((node.name, node.lineno))
    out.sort(key=lambda t: t[1])
    return out


def syntax_error(code: str):
    """Return (lineno, message) of the first syntax error, or None."""
    try:
        ast.parse(code)
        return None
    except SyntaxError as e:
        return (e.lineno or 1, e.msg)
