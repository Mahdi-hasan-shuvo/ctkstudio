"""Tests for the subprocess preview engine (Task 5)."""
import time

from visual_customtkinter_studio.core.preview_engine import PreviewEngine, summarize_error


def test_summarize_error_includes_line_and_exception():
    text = ('Traceback (most recent call last):\n'
            '  line 3:, in <module>\n'
            '    raise ValueError("boom")\n'
            'ValueError: boom\n')
    s = summarize_error(text)
    assert "line 3" in s and "ValueError: boom" in s


def test_summarize_error_without_line_returns_exception():
    assert summarize_error("NameError: x is not defined") == "NameError: x is not defined"


def _write(dirpath, source):
    (dirpath / "app.py").write_text(source, encoding="utf-8")


def test_not_running_before_start():
    eng = PreviewEngine()
    assert eng.is_running() is False


def test_start_and_stop_lifecycle(tmp_path):
    _write(tmp_path, "import time\ntime.sleep(10)\n")
    eng = PreviewEngine()
    eng.start(str(tmp_path))
    assert eng.is_running() is True
    eng.stop()
    # give the OS a moment to reap
    for _ in range(50):
        if not eng.is_running():
            break
        time.sleep(0.05)
    assert eng.is_running() is False
    eng.stop()  # idempotent, must not raise


def test_runtime_error_is_captured_with_line_number(tmp_path):
    _write(tmp_path, "x = 1\ny = 2\nraise ValueError('boom')\n")  # error on line 3
    eng = PreviewEngine()
    eng.start(str(tmp_path))
    eng.wait(timeout=15)
    errors = eng.poll_errors()
    assert errors is not None
    assert "ValueError" in errors
    assert "boom" in errors
    assert "line 3" in errors  # friendly line reference


def test_clean_run_has_no_errors(tmp_path):
    _write(tmp_path, "print('hello')\n")
    eng = PreviewEngine()
    eng.start(str(tmp_path))
    eng.wait(timeout=15)
    assert eng.poll_errors() in (None, "")
