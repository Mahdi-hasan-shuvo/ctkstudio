"""Run a generated app in an isolated subprocess.

The builder never executes user code in its own process. ``start`` launches
``python app.py`` in the project directory; daemon threads drain stdout and
stderr into a queue so the UI never blocks. ``poll_output`` returns everything
printed so far; ``poll_errors`` returns only error text, rewriting ``File "...", line N`` tracebacks into a
friendly ``line N: ...`` reference.
"""
from __future__ import annotations

import os
import queue
import re
import subprocess
import sys
import threading

_TRACE_FILE_LINE = re.compile(r'File "[^"]*", line (\d+)')
_LINE_REF = re.compile(r"line \d+")


def summarize_error(text: str) -> str:
    """Condense a captured traceback into 'line N: Exception: message'."""
    lines = [ln for ln in (text or "").splitlines() if ln.strip()]
    if not lines:
        return ""
    exception = lines[-1].strip()
    line_ref = ""
    for ln in lines:
        m = _LINE_REF.search(ln)
        if m:
            line_ref = m.group(0)
    return f"{line_ref}: {exception}" if line_ref else exception


class PreviewEngine:
    def __init__(self):
        self._proc: subprocess.Popen | None = None
        self._queue: "queue.Queue[tuple[str, str]]" = queue.Queue()
        self._readers: list[threading.Thread] = []

    def start(self, project_dir: str, entry: str = "app.py"):
        """Launch the generated app. Stops any previous preview first."""
        self.stop()
        self._queue = queue.Queue()      # late output of the old process is dropped
        self._proc = subprocess.Popen(
            # the packaged .exe has no interpreter to call, so it runs the app itself
            [sys.executable, "--run-app" if getattr(sys, "frozen", False) else "-u", entry],
            cwd=project_dir,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True, encoding="utf-8", errors="replace",
            env={**os.environ, "PYTHONIOENCODING": "utf-8"},
        )
        self._readers = [
            threading.Thread(target=self._pump, args=(name, pipe, self._queue), daemon=True)
            for name, pipe in (("out", self._proc.stdout), ("err", self._proc.stderr))]
        for t in self._readers:
            t.start()

    @staticmethod
    def _pump(name, pipe, q):
        for line in pipe:
            q.put((name, line))

    def is_running(self) -> bool:
        return self._proc is not None and self._proc.poll() is None

    def wait(self, timeout: float | None = None):
        """Block until the process exits (used by tests / headless runs)."""
        if self._proc is not None:
            try:
                self._proc.wait(timeout=timeout)
            except subprocess.TimeoutExpired:
                pass
        for t in self._readers:
            t.join(timeout=1.0)

    def stop(self):
        """Terminate the preview if running. Idempotent."""
        if self._proc is not None and self._proc.poll() is None:
            self._proc.terminate()
            try:
                self._proc.wait(timeout=3)
            except subprocess.TimeoutExpired:
                self._proc.kill()
        self._proc = None

    def poll_output(self) -> list[tuple[str, str]]:
        """Drain captured output as ``("out" | "err", line)`` pairs."""
        out = []
        while not self._queue.empty():
            out.append(self._queue.get_nowait())
        return out

    def is_drained(self) -> bool:
        """True once the process has ended and all of its output was read."""
        return not self.is_running() and self._queue.empty() and not any(t.is_alive() for t in self._readers)

    def poll_errors(self) -> str | None:
        """Return captured stderr (friendly line refs), or None if empty."""
        chunks = [text for name, text in self.poll_output() if name == "err"]
        if not chunks:
            return None
        raw = "".join(chunks)
        friendly = _TRACE_FILE_LINE.sub(lambda m: f"line {m.group(1)}:", raw)
        return friendly
