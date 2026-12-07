"""V2 code-editor intelligence tests."""
from visual_customtkinter_studio.panels import completion as C


def test_current_word():
    assert C.current_word("x = self.ent") == "ent"
    assert C.current_word("for i in ") == ""
    assert C.current_word("value") == "value"


def test_after_self_dot():
    assert C.after_self_dot("x = self.")
    assert C.after_self_dot("x = self.ent")
    assert not C.after_self_dot("x = ent")


def test_completions_keywords_and_builtins():
    out = C.completions("pr")
    assert "print" in out
    out2 = C.completions("ret")
    assert "return" in out2


def test_completions_self_context_only_widgets():
    out = C.completions("", widget_names=["entry_1", "button_1"], self_context=True)
    assert "entry_1" in out and "button_1" in out
    assert "print" not in out          # builtins excluded in self. context


def test_completions_filters_by_prefix():
    out = C.completions("ent", widget_names=["entry_1", "button_1"], self_context=True)
    assert out == ["entry_1"]


def test_list_defs_finds_functions_and_classes():
    code = "import os\n\ndef foo(self):\n    pass\n\nclass Bar:\n    def baz(self):\n        pass\n"
    defs = C.list_defs(code)
    names = [n for n, _ in defs]
    assert "foo" in names and "Bar" in names and "baz" in names
    # ordered by line number
    assert defs == sorted(defs, key=lambda t: t[1])


def test_list_defs_tolerates_syntax_error():
    assert C.list_defs("def oops(:\n") == []


def test_syntax_error_reports_line():
    err = C.syntax_error("def f(:\n    pass\n")
    assert err is not None and err[0] == 1
    assert C.syntax_error("x = 1\n") is None


def test_snippets_present():
    assert "Event handler" in C.SNIPPETS
    assert "self" in C.SNIPPETS["setup() startup"]
