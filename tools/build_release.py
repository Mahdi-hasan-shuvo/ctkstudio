"""Build the release files into dist/: wheel, sdist and a Windows app (.zip).

    pip install -e .[dev] build pyinstaller
    python tools/build_release.py

Use a new virtual environment: PyInstaller also bundles unrelated packages it finds.
"""
import importlib.util
import shutil
import subprocess
import sys
import tomllib
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
DIST, WORK = ROOT / "dist", ROOT / "build"
VERSION = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]["version"]


def stdlib_modules():
    """Previewed apps may import any of the standard library, so bundle it."""
    skip = {"antigravity", "this", "idlelib", "test", "turtledemo", "lib2to3"}
    for name in sorted(sys.stdlib_module_names - skip):
        try:
            if not name.startswith("_") and importlib.util.find_spec(name):
                yield name
        except (ImportError, ValueError):
            pass


def main():
    for folder in (DIST, WORK):
        shutil.rmtree(folder, ignore_errors=True)
    subprocess.run([sys.executable, "-m", "build", str(ROOT), "--outdir", str(DIST)], check=True)

    WORK.mkdir(exist_ok=True)
    icon = WORK / "ctkstudio.ico"
    Image.open(ROOT / "docs/assets/logo.png").save(icon, sizes=[(s, s) for s in (16, 32, 48, 256)])
    start = WORK / "start.py"
    start.write_text("from visual_customtkinter_studio.main import main\nmain()\n", encoding="utf-8")
    command = [sys.executable, "-m", "PyInstaller", str(start), "--name", "CTkStudio", "--windowed", "--noconfirm",
               "--icon", str(icon), "--paths", str(ROOT), "--distpath", str(WORK / "app"), "--workpath", str(WORK / "tmp"),
               "--specpath", str(WORK), "--collect-all", "customtkinter", "--collect-all", "tkinterdnd2",
               "--exclude-module", "PIL", "--exclude-module", "pytest"]
    for name in stdlib_modules():
        command += ["--hidden-import", name]
    subprocess.run(command, check=True)
    app = WORK / "app" / "CTkStudio"
    shutil.copy(ROOT / "LICENSE", app)
    shutil.copytree(ROOT / "examples", app / "examples")
    shutil.make_archive(str(DIST / f"CTkStudio-{VERSION}-windows-x64"), "zip", WORK / "app", "CTkStudio")
    for f in sorted(DIST.iterdir()):
        print(f"{f.name:45} {f.stat().st_size / 1e6:6.1f} MB")


if __name__ == "__main__":
    main()
