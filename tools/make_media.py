"""Regenerate the images in docs/assets/ from the real application.

    python tools/make_media.py

Opens CTk Studio, performs a short demo with real mouse events and captures the
window, so the pictures always show what the current version does. Keep other
windows out of the way while it runs. Needs Pillow (``pip install -e .[dev]``).
"""
import shutil
import subprocess
import sys
import tempfile
import tkinter as tk
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont, ImageGrab

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from visual_customtkinter_studio.app_window import App  # noqa: E402
from visual_customtkinter_studio.core import code_generator, project_serializer  # noqa: E402

ASSETS = ROOT / "docs" / "assets"
NAVY, PANEL, BLUE, WHITE, DIM = "#0d1220", "#1d2638", "#3b82f6", "#e6eaf2", "#9aa5bb"


def font(size, bold=False):
    return ImageFont.truetype("segoeuib.ttf" if bold else "segoeui.ttf", size)


# --- logo: a widget on a canvas with its selection handles -------------------
def logo_svg():
    handles = "".join(f'<rect x="{x - 4}" y="{y - 4}" width="8" height="8" fill="{WHITE}" stroke="{BLUE}" stroke-width="2"/>'
                      for x in (28, 64, 100) for y in (46, 64, 82) if (x, y) != (64, 64))
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 128 128" role="img" aria-label="CTk Studio">'
            f'<rect width="128" height="128" rx="28" fill="{NAVY}"/>'
            f'<rect x="28" y="46" width="72" height="36" rx="9" fill="{BLUE}"/>'
            f'<path d="M50 57l-8 7 8 7M78 57l8 7-8 7M68 55l-8 18" fill="none" stroke="#fff" stroke-width="4" '
            f'stroke-linecap="round" stroke-linejoin="round"/>{handles}</svg>\n')


def logo_image(size):
    k = size / 128 * 4
    img = Image.new("RGBA", (size * 4, size * 4))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle((0, 0, 128 * k - 1, 128 * k - 1), 28 * k, fill=NAVY)
    d.rounded_rectangle((28 * k, 46 * k, 100 * k, 82 * k), 9 * k, fill=BLUE)
    for pts in (((50, 57), (42, 64), (50, 71)), ((78, 57), (86, 64), (78, 71)), ((68, 55), (60, 73))):
        d.line([(x * k, y * k) for x, y in pts], fill="white", width=int(4 * k), joint="curve")
    for x in (28, 64, 100):
        for y in (46, 64, 82):
            if (x, y) != (64, 64):
                d.rectangle(((x - 5) * k, (y - 5) * k, (x + 5) * k, (y + 5) * k), fill=BLUE)
                d.rectangle(((x - 3) * k, (y - 3) * k, (x + 3) * k, (y + 3) * k), fill=WHITE)
    return img.resize((size, size), Image.LANCZOS)


# --- driving the app ----------------------------------------------------------
class Director:
    def __init__(self):
        self.app = App()
        self.app.geometry("1280x800+20+20")
        self.app.attributes("-topmost", True)
        self.wait(600)
        self.frames, self.mouse = [], None

    def wait(self, ms):
        done = tk.BooleanVar(self.app, False)
        self.app.after(ms, lambda: done.set(True))
        self.app.wait_variable(done)
        self.app.update()

    def grab(self):
        a = self.app
        a.update()
        x, y = a.winfo_rootx(), a.winfo_rooty()
        return ImageGrab.grab((x, y, x + a.winfo_width(), y + a.winfo_height()))

    def frame(self, hold=80):
        img = self.grab()
        if self.mouse:                      # screen grabs leave the pointer out; draw it where the event was
            x, y = self.mouse[0] - self.app.winfo_rootx(), self.mouse[1] - self.app.winfo_rooty()
            ImageDraw.Draw(img).polygon([(x, y), (x, y + 19), (x + 5, y + 15), (x + 13, y + 14)],
                                        fill="white", outline="black")
        self.frames.append((img, hold))

    def drag(self, start, end, steps=9):
        app, (x, y) = self.app, start
        target = app.winfo_containing(int(x), int(y))

        def send(seq, px, py, state=0):
            self.mouse = (int(px), int(py))
            target.event_generate(seq, x=int(px) - target.winfo_rootx(), y=int(py) - target.winfo_rooty(),
                                  rootx=int(px), rooty=int(py), state=state)
        send("<ButtonPress-1>", x, y)
        self.frame(250)
        for i in range(1, steps + 1):
            send("<B1-Motion>", x + (end[0] - x) * i / steps, y + (end[1] - y) * i / steps, 0x100)
            app.update()
            self.frame(60)
        send("<ButtonRelease-1>", *end, 0x100)
        self.wait(120)
        self.frame(450)

    def place(self, kind, x, y):
        """Drag a widget from the library to design coordinates."""
        app, cv = self.app, self.app.canvas_panel
        rows = [w for w in app.library._scroll.winfo_children() if w.winfo_height() == 28]
        row = next(w for w in rows if any(c.cget("text") == kind for c in w.winfo_children() if hasattr(c, "_text")))
        end = (cv.surface.winfo_rootx() + x * cv.scale, cv.surface.winfo_rooty() + y * cv.scale)
        # the app asks Tk for the pointer position; answer with the scripted one
        cv.winfo_pointerx = app.winfo_pointerx = lambda: self.mouse[0]
        cv.winfo_pointery = app.winfo_pointery = lambda: self.mouse[1]
        self.drag((row.winfo_rootx() + 70, row.winfo_rooty() + 14), end)
        return app.model.get(app.selected_id)

    def property(self, key, value):
        e = self.app.inspector._value_widgets[key]["widget"]
        self.mouse = (e.winfo_rootx() + 60, e.winfo_rooty() + 14)
        e._entry.focus_force()
        e.delete(0, "end")
        e.insert(0, value)
        self.frame(350)
        e._entry.event_generate("<Return>")
        self.wait(120)
        self.frame(500)


def record_demo(d):
    app = d.app
    app.model.set_settings(title="Sign in", width=560, height=340)
    app.canvas_panel.fit()
    d.wait(300)
    d.frame(700)
    d.place("Label", 60, 40)
    d.property("text", "Welcome back")
    d.place("Entry", 60, 100)
    h = app.canvas_panel._handles["e"]
    at = (h.winfo_rootx() + 4, h.winfo_rooty() + 4)
    d.drag(at, (at[0] + 200 * app.canvas_panel.scale, at[1]))
    d.place("Button", 60, 170)
    d.property("text", "Sign in")
    d.property("fg_color", "#16a34a")
    d.mouse = None
    d.frame(1800)
    frames = [f.convert("RGB").resize((960, 600), Image.LANCZOS) for f, _ in d.frames]
    palette = frames[-1].quantize(128)
    frames = [f.quantize(palette=palette, dither=Image.Dither.NONE) for f in frames]
    frames[0].save(ASSETS / "demo.gif", save_all=True, append_images=frames[1:],
                   duration=[h for _, h in d.frames], loop=0, optimize=True)


def screenshots(d):
    app = d.app
    app._load_model(project_serializer.load(str(ROOT / "examples/word_counter.vcts.json")))
    app.canvas_panel.select("count_button")
    app.set_status("Ready")
    app.code_editor._set_mode("custom")
    d.wait(500)
    d.grab().save(ASSETS / "screenshot.png", optimize=True)


def exported_app():
    """The example, exported and running on its own."""
    model = project_serializer.load(str(ROOT / "examples/word_counter.vcts.json"))
    with tempfile.TemporaryDirectory() as folder:
        from visual_customtkinter_studio.core.widget_registry import build_default_registry
        code_generator.export_project(model, build_default_registry(), folder)
        shutil.copy(ROOT / "LICENSE", folder)
        script = (
            "import sys, app; from PIL import ImageGrab; a = app.App(); a.geometry('+60+60'); a.attributes('-topmost', True)\n"
            "a.source_entry.insert(0, sys.argv[1]); a.ignore_case.select(); a.count_button.invoke()\n"
            "def snap():\n"
            "    x, y = a.winfo_rootx(), a.winfo_rooty()\n"
            "    ImageGrab.grab((x, y, x + a.winfo_width(), y + a.winfo_height())).save(sys.argv[2], optimize=True); a.destroy()\n"
            "a.after(900, snap); a.mainloop()")
        subprocess.run([sys.executable, "-c", script, "LICENSE", str(ASSETS / "exported-app.png")],
                       cwd=folder, check=True)


def social_card():
    """1280x640: GitHub's social preview size, also used for Open Graph."""
    card = Image.new("RGB", (1280, 640), NAVY)
    d = ImageDraw.Draw(card)
    shot = Image.open(ASSETS / "screenshot.png").convert("RGB").resize((1000, 625), Image.LANCZOS)
    d.rounded_rectangle((598, 78, 1300, 660), 12, fill=PANEL)
    card.paste(shot, (602, 82))
    mark = logo_image(220).crop((36, 66, 184, 154))       # just the widget: the card has the same background
    card.paste(mark, (52, 88), mark)
    d.text((64, 200), "CTk Studio", font=font(68, True), fill=WHITE)
    d.multiline_text((64, 300), "Design CustomTkinter apps\nby drag and drop.\nExport clean Python.", font=font(34), fill=WHITE, spacing=10)
    d.text((64, 508), "Free and open source  ·  MIT", font=font(22), fill=DIM)
    card.save(ASSETS / "social-preview.png", optimize=True)


if __name__ == "__main__":
    ASSETS.mkdir(parents=True, exist_ok=True)
    (ASSETS / "logo.svg").write_text(logo_svg(), encoding="utf-8", newline="\n")
    logo_image(256).save(ASSETS / "logo.png", optimize=True)
    director = Director()
    record_demo(director)
    screenshots(director)
    director.app.destroy()
    exported_app()
    social_card()
    for f in sorted(ASSETS.iterdir()):
        print(f"{f.name:22} {f.stat().st_size / 1024:7.0f} KB")
