"""Run a generated app in an isolated subprocess.

The builder never executes user code in its own process. ``start`` launches
``python app.py`` in the project directory with its stderr piped; a daemon
reader thread drains stderr into a queue so the UI never blocks. ``poll_errors``
returns captured error text, rewriting ``File "...", line N`` tracebacks into a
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
        self._queue: "queue.Queue[str]" = queue.Queue()
        self._reader: threading.Thread | None = None

    def start(self, project_dir: str, entry: str = "app.py"):
        """Launch the generated app. Stops any previous preview first."""
        self.stop()
        # drain any leftover output
        while not self._queue.empty():
            self._queue.get_nowait()
        self._proc = subprocess.Popen(
            [sys.executable, entry],
            cwd=project_dir,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
            text=True,
        )
        self._reader = threading.Thread(target=self._pump, args=(self._proc,), daemon=True)
        self._reader.start()

    def _pump(self, proc: subprocess.Popen):
        assert proc.stderr is not None
        for line in proc.stderr:
            self._queue.put(line)

    def is_running(self) -> bool:
        return self._proc is not None and self._proc.poll() is None

    def wait(self, timeout: float | None = None):
        """Block until the process exits (used by tests / headless runs)."""
        if self._proc is not None:
            try:
                self._proc.wait(timeout=timeout)
            except subprocess.TimeoutExpired:
                pass
        if self._reader is not None:
            self._reader.join(timeout=1.0)

    def stop(self):
        """Terminate the preview if running. Idempotent."""
        if self._proc is not None and self._proc.poll() is None:
            self._proc.terminate()
            try:
                self._proc.wait(timeout=3)
            except subprocess.TimeoutExpired:
                self._proc.kill()
        self._proc = None

    def poll_errors(self) -> str | None:
        """Return captured stderr (friendly line refs), or None if empty."""
        chunks = []
        while not self._queue.empty():
            chunks.append(self._queue.get_nowait())
        if not chunks:
            return None
        raw = "".join(chunks)
        friendly = _TRACE_FILE_LINE.sub(lambda m: f"line {m.group(1)}:", raw)
        return friendly
