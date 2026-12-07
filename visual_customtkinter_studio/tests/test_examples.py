"""Every project in examples/ must load, export and do what it says."""
import subprocess
import sys
from pathlib import Path

from visual_customtkinter_studio.core import code_generator, project_serializer
from visual_customtkinter_studio.core.widget_registry import build_default_registry

EXAMPLES = Path(__file__).parents[2] / "examples"


def test_word_counter(tmp_path):
    model = project_serializer.load(str(EXAMPLES / "word_counter.vcts.json"))
    code_generator.export_project(model, build_default_registry(), str(tmp_path))
    (tmp_path / "in.txt").write_text("The cat the hat", encoding="utf-8")
    script = ("import app; a = app.App(); a.update(); a.source_entry.insert(0, 'in.txt'); a.ignore_case.select();"
              "a.count_button.invoke(); print(a.results.get('1.0', 'end')); a.destroy()")
    p = subprocess.run([sys.executable, "-c", script], cwd=tmp_path, capture_output=True, text=True, timeout=60)
    assert p.returncode == 0, p.stderr
    assert "4 words" in p.stdout and "2  the" in p.stdout
