"""End-to-end GUI tests: real window, real Tk events, measured pixels.

Interactions are sent with ``event_generate`` to whatever widget is under the
point, never by calling handlers directly: handlers can be correct while the
binding that should call them is not. Skipped when there is no display.
"""
import json
import subprocess
import sys
import tkinter as tk

import pytest

from visual_customtkinter_studio import app_window
from visual_customtkinter_studio.core import code_generator as cg
from visual_customtkinter_studio.core import component_store, project_serializer
from visual_customtkinter_studio.core.project_model import ProjectModel
from visual_customtkinter_studio.core.widget_node import new_node
from visual_customtkinter_studio.designer.widget_renderer import outer


SHIFT, CONTROL, ALT = 0x1, 0x4, 0x20000


@pytest.fixture(scope="module")
def window(tmp_path_factory):
    component_store.DEFAULT_STORE = str(tmp_path_factory.mktemp("components"))
    try:
        app = app_window.App()      # one Tk root for the whole module
    except tk.TclError as e:
        if "display" in str(e):
            pytest.skip("no display")
        raise
    app.attributes("-topmost", True)
    yield app
    app.preview.stop()
    app.destroy()


@pytest.fixture
def app(window, monkeypatch):
    for name in ("showinfo", "showerror", "showwarning"):
        monkeypatch.setattr(app_window.messagebox, name, lambda *a, **k: None)
    window.state("normal")
    window.geometry("1360x860+10+10")
    for name in list(window._hidden):
        window.toggle_panel(name)
    for panes in (window.side_panes, window.main_panes):
        panes.sizes = list(panes.defaults)
    window._load_model(ProjectModel())
    window.code_editor._set_mode("generated")
    settle(window)
    window.side_panes.arrange()
    window.main_panes.arrange()
    settle(window)
    window.canvas_panel.set_zoom(1.0)
    settle(window)
    return window


def settle(app, ms=150):
    done = tk.BooleanVar(app, False)
    app.after(ms, lambda: done.set(True))
    app.wait_variable(done)
    app.update()


class Mouse:
    """Sends mouse events to the widget really under the pointer."""

    def __init__(self, app):
        self.app = app

    def _send(self, w, seq, x, y, state):
        w.event_generate(seq, x=x - w.winfo_rootx(), y=y - w.winfo_rooty(), rootx=x, rooty=y, state=state)

    def drag(self, x, y, dx, dy, state=0, button=1, steps=4, release=True):
        x, y = int(x), int(y)
        held = state | {1: 0x100, 2: 0x200}[button]      # real motion events carry the button
        w = self.app.winfo_containing(x, y)
        for _ in range(20):
            if w is not None:
                break
            self.app.lift()                 # another desktop window is in front
            settle(self.app)
            w = self.app.winfo_containing(x, y)
        assert w is not None, f"nothing at {x},{y}"
        self._send(w, f"<ButtonPress-{button}>", x, y, state)
        for i in range(1, steps + 1 if dx or dy else 0):
            self._send(w, f"<B{button}-Motion>", x + dx * i // steps, y + dy * i // steps, held)
            self.app.update()
        if release:
            self._send(w, f"<ButtonRelease-{button}>", x + dx, y + dy, held)
        self.app.update()

    def click(self, x, y, state=0):
        self.drag(x, y, 0, 0, state)


@pytest.fixture
def mouse(app):
    return Mouse(app)


def add(app, kind, x, y, parent=None, **geo):
    """Add a widget at design coordinates through the normal drop path."""
    cv = app.canvas_panel
    if parent is None:
        node = cv.drop(kind, cv.OX + x * cv.scale, cv.OY + y * cv.scale)
    else:
        c = cv._content(parent.id)
        node = cv.drop(kind, c.winfo_rootx() - cv.canvas.winfo_rootx() + x * cv.scale,
                       c.winfo_rooty() - cv.canvas.winfo_rooty() + y * cv.scale)
    node.geometry.update(geo)
    app._on_model_changed()
    app.update()
    return node


def center(app, node):
    w = outer(app.canvas_panel._widgets[node.id])
    return w.winfo_rootx() + w.winfo_width() // 2, w.winfo_rooty() + w.winfo_height() // 2


def handle(app, pos):
    h = app.canvas_panel._handles[pos]
    return h.winfo_rootx() + 4, h.winfo_rooty() + 4


def press_key(app, seq, widget=None, **kw):
    w = widget or app.focus_get()
    w.focus_force()
    app.update()
    w.event_generate(seq, **kw)
    app.update()


# --- layout ----------------------------------------------------------------
def divider(app):
    p = app.main_panes
    return p.winfo_rootx() + p.winfo_width() // 2, p.winfo_rooty() + p.sash_coord(0)[1] + 3


def heights(app):
    return app.canvas_panel.winfo_height(), app.code_editor.winfo_height()


def assert_filled(app):
    """No gaps: every pane edge meets its neighbour and the window edge."""
    a, b = heights(app)
    assert a + b + 6 == app.main_panes.winfo_height()
    widths = [w.winfo_width() for w in (app.library, app.main_panes, app.inspector) if w.winfo_ismapped()]
    assert sum(widths) + 6 * (len(widths) - 1) == app.winfo_width()
    assert app.toolbar.winfo_height() + app.side_panes.winfo_height() + app.status.winfo_height() == app.winfo_height()


@pytest.mark.parametrize("dy", [-150, 120])
def test_dragging_the_divider_resizes_both_panels_live(app, mouse, dy):
    a, b = heights(app)
    mouse.drag(*divider(app), 0, dy, release=False)
    settle(app)
    assert heights(app) == (a + dy, b - dy)         # already moved, before release
    assert_filled(app)


def test_divider_stops_at_minimum_heights(app, mouse):
    mouse.drag(*divider(app), 0, -2000)
    settle(app)
    assert heights(app)[0] >= 160
    mouse.drag(*divider(app), 0, 2000)
    settle(app)
    assert heights(app)[1] >= 110
    assert_filled(app)


def test_double_click_restores_the_default_split(app, mouse):
    before = heights(app)
    mouse.drag(*divider(app), 0, -150)
    settle(app)
    mouse.click(*divider(app))
    mouse.click(*divider(app))
    settle(app)
    assert all(abs(n - o) <= 2 for n, o in zip(heights(app), before))


@pytest.mark.parametrize("size", ["1100x620", "1700x950", "1360x700"])
def test_split_keeps_its_ratio_when_the_window_resizes(app, mouse, size):
    mouse.drag(*divider(app), 0, -100)
    settle(app)
    ratio = heights(app)[0] / app.main_panes.winfo_height()
    app.geometry(size)
    settle(app, 800)
    assert abs(heights(app)[0] / app.main_panes.winfo_height() - ratio) < 0.01
    assert_filled(app)


def test_sidebars_have_fixed_default_widths(app):
    for size in ("1360x860", "1700x950", "1360x860"):
        app.geometry(size)
        settle(app)
        assert abs(app.library.winfo_width() - 205) <= 2
        assert abs(app.inspector.winfo_width() - 290) <= 2


def test_maximize_and_fullscreen_use_the_whole_screen(app):
    app.state("zoomed")
    settle(app, 400)
    assert app.winfo_width() > 1360
    assert_filled(app)
    app.state("normal")
    settle(app, 300)
    app.toggle_fullscreen(True)
    settle(app, 400)
    assert (app.winfo_width(), app.winfo_height()) == (app.winfo_screenwidth(), app.winfo_screenheight())
    assert_filled(app)
    app.toggle_fullscreen(False)
    settle(app, 300)


def test_panels_toggle_and_come_back_at_the_same_size(app):
    before = heights(app), app.library.winfo_width()
    app.toggle_editor_maximized()
    settle(app)
    assert app.code_editor.winfo_height() == app.main_panes.winfo_height()
    app.toggle_editor_maximized()
    app.toggle_panel("library")
    settle(app)
    assert not app.library.winfo_ismapped()
    app.toggle_panel("library")
    settle(app)
    assert (heights(app), app.library.winfo_width()) == before


def test_toolbar_fits_at_the_minimum_window_size(app):
    app.geometry("1100x620")
    settle(app)
    spans = sorted((w.winfo_x(), w.winfo_x() + w.winfo_width())
                   for w in app.toolbar.winfo_children()[-1].winfo_children())
    assert all(a[1] <= b[0] for a, b in zip(spans, spans[1:]))


# --- canvas view -----------------------------------------------------------
def test_fit_shows_the_whole_design_centred_at_any_size(app, mouse):
    cv = app.canvas_panel
    cv.fit()
    for size in ("1360x860", "1100x620", "1700x950"):
        app.geometry(size)
        settle(app, 800)
        s, c = cv.surface, cv.canvas
        left, top = s.winfo_rootx() - c.winfo_rootx(), s.winfo_rooty() - c.winfo_rooty()
        right, bottom = c.winfo_width() - left - s.winfo_width(), c.winfo_height() - top - s.winfo_height()
        assert min(left, top, right, bottom) >= 0
        assert abs(left - right) <= 2 and abs(top - bottom) <= 2


def test_ctrl_wheel_zooms_around_the_pointer(app):
    cv = app.canvas_panel
    node = add(app, "Button", 200, 100)
    x, y = center(app, node)
    cv.canvas.event_generate("<MouseWheel>", delta=120, state=CONTROL, rootx=x, rooty=y,
                             x=x - cv.canvas.winfo_rootx(), y=y - cv.canvas.winfo_rooty())
    settle(app)
    assert cv.zoom == 1.1
    nx, ny = center(app, node)
    assert abs(nx - x) <= 3 and abs(ny - y) <= 3


def test_pan_moves_the_design_and_editing_still_works(app, mouse):
    cv = app.canvas_panel
    node = add(app, "Button", 200, 100)
    x, y = center(app, node)
    mouse.drag(x, y, 40, 30, button=2)
    assert center(app, node) == (x + 40, y + 30)
    mouse.drag(*center(app, node), 50, 0)
    assert node.geometry["x"] == 250


# --- selecting, moving, resizing ------------------------------------------
def test_handle_drag_resizes_and_keeps_the_selection(app, mouse):
    node = add(app, "Button", 100, 100)
    app.canvas_panel.select(node.id)
    mouse.drag(*handle(app, "e"), 60, 0)
    assert node.geometry["width"] == 200
    assert app.canvas_panel.selected_id == node.id
    mouse.drag(*center(app, node), 50, 30)           # the next gesture is unaffected
    assert (node.geometry["x"], node.geometry["y"]) == (150, 130)
    app.cmd_undo()
    app.cmd_undo()
    assert (node.geometry["x"], node.geometry["width"]) == (100, 140)


def test_west_handle_never_moves_the_right_edge(app, mouse):
    node = add(app, "Frame", 100, 100)
    app.canvas_panel.select(node.id)
    mouse.drag(*handle(app, "w"), 500, 0)
    assert node.geometry["x"] + node.geometry["width"] == 300
    assert node.geometry["width"] == 20


def test_nested_widget_can_be_resized_with_the_mouse(app, mouse):
    frame = add(app, "Frame", 100, 60, width=300, height=200)
    child = add(app, "Button", 40, 40, parent=frame)
    assert child.parent_id == frame.id
    app.canvas_panel.select(child.id)
    mouse.drag(*handle(app, "se"), 40, 20)
    assert child.geometry["width"] == 180


@pytest.mark.parametrize("zoom", [0.5, 1.0, 1.5])
def test_mouse_distance_matches_design_distance_at_any_zoom(app, mouse, zoom):
    app.canvas_panel.set_zoom(zoom)
    settle(app)
    node = add(app, "Button", 100, 100)
    mouse.drag(*center(app, node), int(100 * zoom), 0)
    assert node.geometry["x"] == 200


def test_a_plain_click_never_moves_or_presses_a_widget(app, mouse):
    node = add(app, "Checkbox", 103, 97)
    node.geometry.update(x=103, y=97)
    app._on_model_changed()
    undo = len(app.history._undo)
    mouse.drag(*center(app, node), 1, 1)
    assert (node.geometry["x"], node.geometry["y"], len(app.history._undo)) == (103, 97, undo)
    assert app.canvas_panel._widgets[node.id].get() == 0


def test_group_moves_keep_relative_positions(app, mouse):
    a, b = add(app, "Button", 100, 100), add(app, "Button", 100, 200)
    b.geometry.update(x=107)
    app._on_model_changed()
    mouse.click(*center(app, a))
    mouse.click(*center(app, b), state=SHIFT)
    mouse.drag(*center(app, a), 60, 0)
    assert b.geometry["x"] - a.geometry["x"] == 7 and a.geometry["x"] != 100
    app.cmd_undo()
    assert (a.geometry["x"], b.geometry["x"]) == (100, 107)


def test_marquee_selects(app, mouse):
    a, b = add(app, "Button", 100, 100), add(app, "Button", 100, 200)
    s = app.canvas_panel.surface
    mouse.drag(s.winfo_rootx() + 60, s.winfo_rooty() + 60, 250, 250)
    assert app.canvas_panel.selected_ids == {a.id, b.id}


def test_dragging_into_and_out_of_a_frame_reparents(app, mouse):
    frame = add(app, "Frame", 300, 60, width=300, height=200)
    node = add(app, "Button", 40, 100)
    x, y = center(app, node)
    tx, ty = center(app, frame)
    mouse.drag(x, y, tx - x, ty - y)
    assert node.parent_id == frame.id
    assert abs(center(app, node)[0] - tx) <= 6           # it stays where it was dropped
    s = app.canvas_panel.surface
    x, y = center(app, node)
    mouse.drag(x, y, s.winfo_rootx() + 120 - x, 0)
    assert node.parent_id == app.model.root_id
    app.cmd_undo()
    app.cmd_undo()
    assert node.parent_id == app.model.root_id and node.geometry["x"] == 40


def test_drop_lands_under_the_pointer_in_the_visible_tab(app, mouse):
    tv = add(app, "Tabview", 100, 60, width=400, height=300)
    live = app.canvas_panel._widgets[tv.id]
    mouse.click(*[v + 4 for v in (live._segmented_button._buttons_dict["Tab 2"].winfo_rootx(),
                                  live._segmented_button._buttons_dict["Tab 2"].winfo_rooty())])
    assert live.get() == "Tab 2"
    cv = app.canvas_panel
    px, py = live.winfo_rootx() + 100, live.winfo_rooty() + 120
    node = cv.drop("Button", px - cv.canvas.winfo_rootx(), py - cv.canvas.winfo_rooty())
    app.update()
    w = cv._widgets[node.id]
    assert node.geometry["slot"] == "Tab 2"
    assert abs(w.winfo_rootx() - px) <= 5 and abs(w.winfo_rooty() - py) <= 5


def test_palette_drag_creates_a_widget(app, mouse, monkeypatch):
    row = [w for w in app.library._scroll.winfo_children() if w.winfo_class() == "Frame" and w.winfo_height() == 28][2]
    cv = app.canvas_panel
    monkeypatch.setattr(cv, "winfo_pointerx", lambda: cv.surface.winfo_rootx() + 200)
    monkeypatch.setattr(cv, "winfo_pointery", lambda: cv.surface.winfo_rooty() + 100)
    mouse.drag(row.winfo_rootx() + 60, row.winfo_rooty() + 12, 300, 100)
    assert [n.type for n in app.model.children_of(app.model.root_id)] == ["Button"]
    assert app._ghost is None


# --- keyboard --------------------------------------------------------------
def test_typing_never_triggers_design_shortcuts(app):
    node = add(app, "Button", 100, 100)
    app.canvas_panel.select(node.id)
    for widget in (app.inspector._value_widgets["text"]["widget"]._entry, app.code_editor.views["custom"].text):
        app.code_editor._set_mode("custom")
        for seq in ("<BackSpace>", "<Delete>", "<Control-d>", "<Control-g>", "<Left>", "<Control-z>"):
            press_key(app, seq, widget)
    assert [n.id for n in app.model.children_of(app.model.root_id)] == [node.id]
    assert node.geometry["x"] == 100


def test_canvas_shortcuts(app, mouse):
    node = add(app, "Button", 100, 100)
    mouse.click(*center(app, node))
    assert app.focus_get() is app.canvas_panel.canvas
    press_key(app, "<Right>")
    press_key(app, "<Control-Down>")
    assert (node.geometry["x"], node.geometry["y"]) == (110, 101)
    press_key(app, "<Control-c>")
    press_key(app, "<Control-v>")
    assert len(app.model.nodes) == 3
    press_key(app, "<Delete>")
    assert len(app.model.nodes) == 2


def test_duplicate_copies_children_with_unique_names(app):
    frame = add(app, "Frame", 100, 60, width=300, height=200)
    add(app, "Label", 10, 10, parent=frame)
    add(app, "Label", 10, 60, parent=frame)
    app.canvas_panel.select(frame.id)
    app.duplicate_selected()
    assert len(app.model.get(app.selected_id).children) == 2
    names = [n.name for n in app.model.nodes.values()]
    assert len(names) == len(set(names))


# --- inspector -------------------------------------------------------------
def type_into(app, key, value):
    e = app.inspector._value_widgets[key]["widget"]
    e._entry.focus_force()
    app.update()
    e.delete(0, "end")
    e.insert(0, value)
    return e


def test_pending_edit_is_saved_to_the_right_widget(app, mouse):
    a, b = add(app, "Button", 100, 100), add(app, "Button", 100, 200)
    mouse.click(*center(app, a))
    type_into(app, "text", "Typed")
    mouse.click(*center(app, b))
    assert (a.props["text"], b.props["text"]) == ("Typed", "Button")


@pytest.mark.parametrize("key,bad", [("fg_color", "redd"), ("name", "my btn"), ("name", "title"), ("geo_width", "abc"),
                                     ("geo_width", "0"), ("corner_radius", "-4")])
def test_invalid_values_are_rejected(app, key, bad):
    node = add(app, "Button", 100, 100)
    key = "__name__" if key == "name" else key
    before = (dict(node.props), node.name, dict(node.geometry))
    e = type_into(app, key, bad)
    e._entry.event_generate("<Return>")
    app.update()
    assert (node.props, node.name, node.geometry) == before
    assert e.get() != bad


def test_optional_number_can_be_cleared(app):
    node = add(app, "Button", 100, 100)
    type_into(app, "corner_radius", "12")._entry.event_generate("<Return>")
    assert node.props["corner_radius"] == 12
    type_into(app, "corner_radius", "")._entry.event_generate("<Return>")
    assert "corner_radius" not in node.props


def test_switches_follow_undo(app):
    node = add(app, "FileUpload", 100, 60)
    field = app.inspector._value_widgets["allow_multiple"]
    field["widget"].toggle()
    assert node.props["allow_multiple"] is True
    app.cmd_undo()
    assert field["widget"].get() == 0


def test_window_size_is_editable_and_undoable(app):
    app.canvas_panel.select(None)
    type_into(app, "width", "700")._entry.event_generate("<Return>")
    app.update()
    assert app.canvas_panel.surface.winfo_width() == round(700 * app.canvas_panel.scale)
    app.canvas_panel.canvas.focus_force()
    app.cmd_undo()
    assert app.model.settings["width"] == 900


# --- editor ----------------------------------------------------------------
def test_opening_a_project_replaces_the_editor_content(app):
    ed = app.code_editor
    ed._set_mode("custom")
    ed.text.insert("end", "\ndef old(self): pass")
    app.update()
    model = ProjectModel()
    model.custom_code = "def new(self): pass"
    app._load_model(model)
    press_key(app, "<Right>", ed.text)
    press_key(app, "<Control-z>", ed.text)
    assert "new" in ed.text.get("1.0", "end") and model.custom_code == "def new(self): pass"


def test_colours_line_up_when_code_starts_with_blank_lines(app):
    view = app.code_editor.views["custom"]
    view.set("\n\ndef go(self):\n    return 'x'\n")
    assert "Token.Keyword" in view.text.tag_names("3.0")
    assert "Token.Name.Function" in view.text.tag_names("3.4")
    assert "Token.Literal.String" in view.text.tag_names("4.12")


def test_editing_keys(app):
    ed = app.code_editor
    ed._set_mode("custom")
    ed.views["custom"].set("x")
    ed.text.delete("1.0", "end")
    ed.text.insert("1.0", "def go(self):")
    press_key(app, "<Return>", ed.text)
    assert ed.text.get("2.0", "2.end") == "    "
    press_key(app, "<Tab>", ed.text)
    assert ed.text.get("2.0", "2.end") == " " * 8
    press_key(app, "<BackSpace>", ed.text)
    assert ed.text.get("2.0", "2.end") == "    "


def test_completion_after_self_dot(app):
    node = add(app, "Entry", 100, 100)
    ed = app.code_editor
    ed._set_mode("custom")
    ed.text.delete("1.0", "end")
    ed.text.insert("1.0", "x = self")
    press_key(app, "<KeyPress-period>", ed.text)
    press_key(app, "<KeyRelease-period>", ed.text)
    assert ed._ac_list.get(0, "end") == (node.name,)
    press_key(app, "<Return>", ed.text)
    assert ed.text.get("1.0", "end-1c") == f"x = self.{node.name}"


def test_generated_view_keeps_its_scroll_position(app):
    for i in range(30):
        app.model.add(new_node("Label", f"l{i}", app.model.root_id, props={"text": "x"}), app.model.root_id)
    ed = app.code_editor
    ed.text.yview_moveto(0.5)
    app.update()
    top = int(ed.text.index("@0,0").split(".")[0])
    app.model.set_prop(app.model.get(app.model.root_id).children[0], "text", "changed")
    app.update()
    assert abs(int(ed.text.index("@0,0").split(".")[0]) - top) <= 1


# --- preview, saving, undo state ------------------------------------------
def wait_for_preview(app):
    for _ in range(80):
        settle(app, 150)
        if app._preview_job is None:
            return
    raise AssertionError("preview did not end")


def test_preview_shows_prints_and_links_errors_to_custom_code(app):
    app.model.custom_code = "import math\n\ndef setup(self):\n    print('π =', round(math.pi, 2))\n    boom()\n"
    app.code_editor.load_project()
    app.cmd_preview()
    wait_for_preview(app)
    out = app.code_editor.views["output"].get()
    assert "π = 3.14" in out and "NameError" in out and "Custom Code, line 5" in out
    assert app.code_editor._mode == "output"


def test_unsaved_changes_are_never_dropped_silently(app, monkeypatch, tmp_path):
    asked = []
    monkeypatch.setattr(app_window.messagebox, "askyesnocancel", lambda *a, **k: asked.append(1))     # Cancel
    assert not app.is_dirty()
    node = add(app, "Button", 100, 100)
    app.cmd_new()
    assert asked and node.id in app.model.nodes
    path = str(tmp_path / "p.vcts.json")
    monkeypatch.setattr(app_window.filedialog, "asksaveasfilename", lambda **k: path)
    assert app.cmd_save() and not app.is_dirty()
    assert project_serializer.load(path).get(node.id).props == node.props


def test_undo_button_is_enabled_by_the_first_change(app):
    assert app.toolbar.undo_btn.cget("state") == "disabled"
    add(app, "Button", 100, 100)
    assert app.toolbar.undo_btn.cget("state") == "normal"


def test_a_change_only_touches_the_widget_that_changed(app):
    nodes = [add(app, "Button", 40, 40 * i) for i in range(1, 5)]
    before = {n.id: app.canvas_panel._widgets[n.id] for n in nodes}
    app.model.set_prop(nodes[1].id, "text", "New")
    after = app.canvas_panel._widgets
    assert [after[n.id] is before[n.id] for n in nodes] == [True, False, True, True]


# --- canvas == exported app -------------------------------------------------
MEASURE = """
import json, app
a = app.App(); a.update(); a.after(600, a.quit); a.mainloop()    # CTk shows/hides scrollbars on a timer
def walk(w, rx, ry):
    for c in w.children.values():
        if c.winfo_viewable():
            yield [c.winfo_class(), c.winfo_rootx()-rx, c.winfo_rooty()-ry, c.winfo_width(), c.winfo_height()]
            yield from walk(c, rx, ry)
out = {}
for n in json.loads(open("names.json").read()):
    w = getattr(a, n); w = getattr(w, "_parent_frame", w)
    out[n] = [[w.winfo_rootx()-a.winfo_rootx(), w.winfo_rooty()-a.winfo_rooty(), w.winfo_width(), w.winfo_height()],
              list(walk(w, w.winfo_rootx(), w.winfo_rooty()))]
print(json.dumps(out)); a.destroy()
"""


def measure_export(model, registry, folder, single=False):
    folder.mkdir()
    if single:
        (folder / "app.py").write_text(cg.generate_single_file(model, registry, None), encoding="utf-8")
    else:
        cg.export_project(model, registry, str(folder))
    (folder / "names.json").write_text(json.dumps([n.name for n in model.nodes.values() if n.id != model.root_id]))
    p = subprocess.run([sys.executable, "-c", MEASURE], cwd=folder, capture_output=True, text=True, timeout=60)
    assert p.returncode == 0, p.stderr
    return json.loads(p.stdout.splitlines()[-1])


def measure_canvas(app):
    surface, out = app.canvas_panel.surface, {}

    def walk(w, rx, ry):
        for c in w.children.values():
            if c.winfo_viewable():
                yield [c.winfo_class(), c.winfo_rootx() - rx, c.winfo_rooty() - ry, c.winfo_width(), c.winfo_height()]
                yield from walk(c, rx, ry)
    for nid, widget in app.canvas_panel._widgets.items():
        w = outer(widget)
        out[app.model.get(nid).name] = [
            [w.winfo_rootx() - surface.winfo_rootx(), w.winfo_rooty() - surface.winfo_rooty(),
             w.winfo_width(), w.winfo_height()], list(walk(w, w.winfo_rootx(), w.winfo_rooty()))]
    return out


@pytest.mark.parametrize("factor", [0.5, 1.0, 1.7])
def test_every_widget_matches_the_exported_app_to_the_pixel(app, tmp_path, factor):
    """Default size first, then resized in place — as dragging a handle does."""
    app.model.set_settings(width=1500, height=3000)
    y, nodes = 10, []
    for kind in app.registry.list_types():
        spec = app.registry.get_spec(kind)
        w, h = spec["default_size"]
        node = new_node(kind, f"w_{kind.lower()}", app.model.root_id, props=dict(spec["defaults"]),
                        geometry=dict(x=10, y=y, width=w, height=h))
        app.model.add(node, app.model.root_id)
        nodes.append(node)
        if kind in ("Frame", "ScrollableFrame", "Tabview"):
            for inner in ("FilePicker", "Button"):
                app.model.add(new_node(inner, f"in_{kind}_{inner}".lower(), node.id, props={},
                                       geometry=dict(x=10, y=10 if inner == "Button" else 60, width=120, height=30)), node.id)
        y += int(h * 1.7) + 10
    for node in nodes:
        app.model.resize(node.id, int(node.geometry["width"] * factor), int(node.geometry["height"] * factor))
    settle(app, 600)
    canvas, export = measure_canvas(app), measure_export(app.model, app.registry, tmp_path / "x")
    assert canvas == export
    for node in nodes:                       # and what the inspector says is what you get
        if factor >= 1:
            assert export[node.name][0][2:] == [node.geometry["width"], node.geometry["height"]], node.type


def test_mouse_resize_reaches_both_exports_and_matches_the_model(app, mouse, tmp_path):
    frame = add(app, "Frame", 400, 40, width=380, height=220)
    kinds = [add(app, "FilePicker", 40, 40), add(app, "Button", 40, 120), add(app, "Entry", 40, 200),
             add(app, "Button", 20, 20, parent=frame), frame]
    for node in kinds:
        app.canvas_panel.select(node.id)
        mouse.drag(*handle(app, "se"), 70, 30)
    app.canvas_panel.select(kinds[1].id)     # shrink below the text: stores the real size
    mouse.drag(*handle(app, "se"), -400, -400)
    settle(app)
    canvas = measure_canvas(app)
    assert canvas == measure_export(app.model, app.registry, tmp_path / "project")
    assert canvas == measure_export(app.model, app.registry, tmp_path / "single", single=True)
    for n in kinds:
        assert canvas[n.name][0][2:] == [n.geometry["width"], n.geometry["height"]]


def test_imported_pack_layout_matches_export_and_converts_when_dragged(app, mouse, tmp_path):
    for name in ("a", "b"):
        app.model.add(new_node("Button", name, app.model.root_id, props={"text": name},
                               geometry=dict(manager="pack", x=20, y=20, width=120, height=30)), app.model.root_id)
    settle(app)
    assert measure_canvas(app) == measure_export(app.model, app.registry, tmp_path / "x")
    node = next(n for n in app.model.nodes.values() if n.name == "b")
    x, y = center(app, node)
    mouse.drag(x, y, 0, 100)
    assert node.geometry["manager"] == "place"
    assert abs(center(app, node)[1] - y - 100) <= 6
    app.cmd_undo()
    assert node.geometry["manager"] == "pack"
    settle(app)
    assert measure_canvas(app) == measure_export(app.model, app.registry, tmp_path / "y")


def test_every_inspector_property_is_accepted_by_ctk(app):
    """A value the inspector offers must never crash the exported app."""
    from visual_customtkinter_studio.designer.widget_renderer import render
    for kind in app.registry.list_types():
        spec = app.registry.get_spec(kind)
        for f in spec["prop_schema"]:
            value = {"color": "#336699", "int": 3, "bool": True, "text": "12"}.get(f["kind"]) or f["choices"][-1]
            node = new_node(kind, "w", app.model.root_id, props={**spec["defaults"], f["key"]: value},
                            geometry=dict(x=0, y=0, width=200, height=200))
            widget, error = render(node, app.canvas_panel.surface, app.registry)
            outer(widget).destroy()
            assert error is None, f"{kind}.{f['key']}: {error}"


# --- pasted code -----------------------------------------------------------
def paste(app, code):
    ed = app.code_editor
    ed._set_mode("custom")
    ed.text.focus_force()
    ed.text.tag_add("sel", "1.0", "end-1c")
    app.clipboard_clear()
    app.clipboard_append(code)
    ed.text.event_generate("<<Paste>>")
    settle(app, 300)


def click(mouse, widget):
    mouse.drag(widget.winfo_rootx() + widget.winfo_width() // 2, widget.winfo_rooty() + widget.winfo_height() // 2, 0, 0)


def answer(monkeypatch, value):
    monkeypatch.setattr(app_window.messagebox, "askyesnocancel", lambda *a, **k: value)


@pytest.mark.parametrize("sample", ["CLASS_APP", "SCRIPT_APP", "MAIN_APP"])
def test_pasted_program_moves_to_the_canvas_and_matches_the_export(app, mouse, tmp_path, sample):
    from visual_customtkinter_studio.tests import test_code_sync
    code = getattr(test_code_sync, sample)
    # widgets made in a loop exist only in the running app and would stretch their parent
    code = "\n".join(t for t in code.split("\n") if "range(len" not in t and "Opt {i}" not in t)
    paste(app, code)
    ed = app.code_editor
    settle(app, 400)
    assert len(app.model.nodes) > 2 and not ed.notice.winfo_ismapped()
    assert ed.views["custom"].get() == app.model.custom_code == code        # kept as it is
    app.canvas_panel.set_zoom(1.0)
    settle(app, 500)
    cg.export_project(app.model, app.registry, str(tmp_path))
    _, export = test_code_sync.run(tmp_path)
    assert visible_boxes(app.canvas_panel.surface) == sorted([kind, *box] for kind, _text, *box in export["widgets"])

    app.cmd_preview()
    settle(app, 2500)
    assert app.preview.is_running() and not app._preview_errors
    app.cmd_stop()
    wait_for_preview(app)

    moved = app.model.custom_code
    press_key(app, "<Control-z>", app.canvas_panel.canvas)
    assert ed.views["custom"].get() == app.model.custom_code == code and len(app.model.nodes) == 1
    app.cmd_redo()
    assert ed.views["custom"].get() == moved and len(app.model.nodes) > 2


def test_a_pasted_program_can_replace_or_join_the_design(app, mouse, monkeypatch):
    add(app, "Slider", 100, 100)
    code = "import customtkinter as ctk\napp = ctk.CTk()\nb = ctk.CTkButton(app)\nb.pack()\napp.mainloop()\n"
    for choice, expected in ((None, ["Slider"]), (False, ["Slider", "Button"]), (True, ["Button"])):
        answer(monkeypatch, choice)
        paste(app, code)
        assert [n.type for n in app.model.children_of(app.model.root_id)] == expected
        if choice is not None:
            app.cmd_undo()
            assert [n.type for n in app.model.children_of(app.model.root_id)] == ["Slider"]


def test_errors_are_visible_and_stop_the_export(app, monkeypatch, tmp_path):
    app.geometry("1100x700+10+10")
    paste(app, "x = 1\ndef go(self):\n    print('a' 3)\n")
    label = app.code_editor.err_label
    assert "line 3" in label.cget("text") and label.winfo_viewable()
    assert label.winfo_width() >= 400                           # not squeezed into the tab bar
    path = tmp_path / "out.py"
    monkeypatch.setattr(app_window.filedialog, "asksaveasfilename", lambda **k: str(path))
    app.cmd_export_single()
    assert not path.exists() and "line 3" in app.status.cget("text")
    paste(app, "def go(self):\n    print('a')\n")
    assert not app.code_editor.notice.winfo_ismapped()
    app.cmd_export_single()
    assert path.exists()


def test_design_changes_never_undo_typing(app):
    ed = app.code_editor
    ed._set_mode("custom")
    ed.text.delete("1.0", "end")
    ed.text.insert("1.0", "value = 1")
    add(app, "Button", 100, 100)                                # before Tk reports the edit
    assert ed.views["custom"].get() == app.model.custom_code == "value = 1"


def test_undoing_a_move_keeps_later_code_edits_for_redo(app, mouse):
    app.code_editor._set_mode("custom")                         # typed, not pasted: the button moves it
    app.code_editor.text.delete("1.0", "end")
    app.code_editor.text.insert("1.0", "def setup(self):\n    self.a = ctk.CTkEntry(self)\n    self.a.pack()\n    print(1)\n")
    settle(app, 300)
    click(mouse, app.code_editor.move_btn)
    app.code_editor.text.insert("end", "later = 1\n")
    app.update()
    app.cmd_undo()
    assert "CTkEntry" in app.model.custom_code
    app.cmd_redo()
    assert "later = 1" in app.code_editor.views["custom"].get()


def test_a_centred_widget_can_be_dragged(app, mouse):
    node = new_node("Button", "b", app.model.root_id, geometry=dict(
        x=0, y=0, width=120, height=30, options={"relx": 0.5, "rely": 0.5, "anchor": "center"}))
    app.model.add(node, app.model.root_id)
    settle(app)
    x, y = center(app, node)
    mouse.drag(x, y, 40, -60)
    moved = center(app, node)
    assert abs(moved[0] - x - 40) <= 6 and abs(moved[1] - y + 60) <= 6 and "options" not in node.geometry


def visible_boxes(window):
    """Every CustomTkinter widget on screen, as the driver in test_code_sync lists them."""
    def walk(w):
        for c in w.winfo_children():
            if c.winfo_viewable():
                if type(c).__name__.startswith("CTk"):
                    yield [type(c).__name__, c.winfo_rootx() - window.winfo_rootx(),
                           c.winfo_rooty() - window.winfo_rooty(), c.winfo_width(), c.winfo_height()]
                yield from walk(c)
    return sorted(walk(window))


@pytest.fixture
def dashboard(app):
    from visual_customtkinter_studio.tests.test_code_sync import DASHBOARD
    paste(app, DASHBOARD)
    app.toggle_panel("editor")
    app.state("zoomed")
    settle(app, 300)
    app.canvas_panel.set_zoom(1.0)
    settle(app, 600)
    return app


def test_canvas_looks_like_the_original_program(dashboard, tmp_path):
    from visual_customtkinter_studio.tests import test_code_sync
    (tmp_path / "original.py").write_text(test_code_sync.DASHBOARD, encoding="utf-8")
    _, original = test_code_sync.run(tmp_path, "original.py")
    expected = sorted([kind, *box] for kind, _text, *box in original["widgets"])
    assert len(expected) > 30 and visible_boxes(dashboard.canvas_panel.surface) == expected


def test_every_pasted_widget_can_be_selected_and_edited(dashboard, mouse):
    app, canvas = dashboard, dashboard.canvas_panel
    nodes = [n for n in app.model.nodes.values() if n.id != app.model.root_id]
    assert len(nodes) == 18
    for node in nodes:
        w = outer(canvas._widgets[node.id])
        inset = 3 if node.children else min(12, w.winfo_width() // 2)           # a container's own edge
        mouse.drag(w.winfo_rootx() + inset, w.winfo_rooty() + (3 if node.children else w.winfo_height() // 2), 0, 0)
        assert canvas.selected_id == node.id, node.name
        settle(app, 30)
        for key, value in (("x", 37), ("width", 211)):
            before = cg.generate_ui(app.model, app.registry)
            field = app.inspector._value_widgets["geo_" + key]
            old = [int(app.inspector._value_widgets["geo_" + k]["widget"].get()) for k in ("x", "y", "width", "height")]
            field["widget"].delete(0, "end")
            field["widget"].insert(0, str(value))
            field["commit"]()
            settle(app, 30)
            w = outer(canvas._widgets[node.id])
            parent = canvas._content(node.parent_id, node.geometry.get("slot"))
            now = [w.winfo_rootx() - parent.winfo_rootx(), w.winfo_rooty() - parent.winfo_rooty(),
                   w.winfo_width(), w.winfo_height()]
            want = [value, *old[1:]] if key == "x" else None
            assert want is None or now == want, (node.name, key, now, want)
            assert now[2] == value or key == "x", (node.name, key, now)
            assert cg.generate_ui(app.model, app.registry) != before
            app.cmd_undo()
            assert cg.generate_ui(app.model, app.registry) == before
            settle(app, 30)


def test_an_imported_program_keeps_its_code_through_edit_and_export(app, mouse, monkeypatch, tmp_path):
    from visual_customtkinter_studio.tests.test_source_sync import FORM, changed
    (tmp_path / "form.py").write_text(FORM, encoding="utf-8")
    monkeypatch.setattr(app_window.filedialog, "askopenfilename", lambda **k: str(tmp_path / "form.py"))
    app.cmd_import_py()
    settle(app, 400)
    ed, nodes = app.code_editor, {n.name: n for n in app.model.nodes.values()}
    start = app.model.custom_code
    assert len(nodes) == 26 and start.startswith(FORM.rstrip())

    mouse.drag(*center(app, nodes["start_btn"]), 0, 30)                     # move with the mouse
    assert nodes["start_btn"].geometry["y"] > 390
    removed, added = changed(start, app.model.custom_code)
    assert len(removed) == len(added) == 1 and added[0].startswith("app.start_btn.place(")
    app.canvas_panel.select(nodes["filename_button"].id)
    type_into(app, "text", "Open")
    app.inspector.flush_pending()
    moved = app.model.custom_code
    assert len(changed(start, moved)[1]) == 2 and ed.views["custom"].get() == moved

    app.canvas_panel.select(nodes["filename_entry"].id)                     # the Browse handler needs it
    app.delete_selected()
    assert "filename_entry" in app.status.cget("text") and app.model.custom_code == moved
    assert nodes["filename_entry"].id in app.model.nodes

    ed._set_mode("custom")                                                  # typing reaches the design
    ed.text.insert("end", "# my note\n")
    at = ed.text.search("text='Start'", "1.0")
    ed.text.insert(f"{at}+6c", "Re")
    settle(app, 1500)
    assert any(n.props.get("text") == "ReStart" for n in app.model.nodes.values())
    app.cmd_undo()
    assert app.model.custom_code == ed.views["custom"].get() == moved

    out = tmp_path / "out"
    out.mkdir()
    (out / "app.py").write_text("old = 1\n", encoding="utf-8")              # an older export
    monkeypatch.setattr(app_window.filedialog, "askdirectory", lambda **k: str(out))
    monkeypatch.setattr(app_window.messagebox, "askyesno", lambda *a, **k: True)
    app.cmd_export_project()
    assert (out / "app.py").read_text(encoding="utf-8") == moved
    app.cmd_undo()
    app.cmd_undo()
    assert app.model.custom_code == start                                   # exactly, not just equivalent
