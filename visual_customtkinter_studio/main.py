"""Entry point for CTk Studio."""
import os
import runpy
import sys

RUN_APP = "--run-app"


def run_app(path):
    """Run an exported app inside the packaged .exe, which has no python.exe."""
    for fd, name in ((1, "stdout"), (2, "stderr")):
        stream = getattr(sys, name)
        if stream is None:                              # a windowed exe may start without streams
            setattr(sys, name, open(fd, "w", encoding="utf-8", errors="replace", buffering=1))
        else:
            stream.reconfigure(encoding="utf-8", errors="replace", line_buffering=True)
    path = os.path.abspath(path)
    sys.argv = [path]
    sys.path.insert(0, os.path.dirname(path))
    runpy.run_path(path, run_name="__main__")


def main():
    if sys.argv[1:2] == [RUN_APP]:
        import traceback
        try:
            run_app(sys.argv[2])
        except Exception:                               # print it; PyInstaller would show a dialog
            traceback.print_exc()
            sys.exit(1)
        return
    from visual_customtkinter_studio.app_window import App
    App().mainloop()


if __name__ == "__main__":
    main()
