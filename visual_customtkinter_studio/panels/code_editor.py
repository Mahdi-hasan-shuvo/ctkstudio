"""Bottom panel: generated code, the user's own code, and preview output.

Each tab is its own :class:`CodeView` (gutter + text + scrollbars), so cursor,
scroll position and undo history survive switching tabs. Custom code is stored
on the model as it is typed and becomes part of the exported app.
"""
from __future__ import annotations

import re
import tkinter as tk
from tkinter import font as tkfont

import customtkinter as ctk
from pygments.lexers import PythonLexer
from pygments.token import Token

from visual_customtkinter_studio import theme as T
from visual_customtkinter_studio.core import code_sync
from visual_customtkinter_studio.core.code_generator import generate_ui
from visual_customtkinter_studio.panels import completion as C

_TOKEN_COLORS = {
    Token.Keyword: "#c792ea",
    Token.Name.Builtin: "#ffcb6b",
    Token.Name.Builtin.Pseudo: "#f07178",        # self, cls
    Token.Name.Exception: "#ffcb6b",
    Token.Name.Function: "#82aaff",
    Token.Name.Class: "#ffcb6b",
    Token.Name.Decorator: "#c792ea",
    Token.Literal.String: "#c3e88d",
    Token.Literal.String.Interpol: "#89ddff",
    Token.Literal.String.Escape: "#89ddff",
    Token.Literal.String.Doc: "#8fae7a",
    Token.Literal.Number: "#f78c6c",
    Token.Comment: "#6f7d96",
    Token.Operator: "#89ddff",
    Token.Operator.Word: "#c792ea",
}
# keep blank first lines: the default lexer strips them and shifts every colour
_LEXER = PythonLexer(stripnl=False, ensurenl=False)
_TRACE = re.compile(r'File "[^"]*[\\/]app\.py", line (\d+)')

_PLACEHOLDER = (
    "# Your own Python: imports, variables, functions and handlers.\n"
    "# Functions that take `self` become methods of the app, so every widget\n"
    "# is available as self.<name>. This code is never overwritten.\n"
    "#\n"
    "# def submit(self):\n"
    "#     print(self.entry_1.get())\n"
)


class CodeView(tk.Frame):
    """A text area with line numbers, scrollbars and Python highlighting."""

    def __init__(self, master, font, editable=False, highlight=True):
        super().__init__(master, bg=T.BG_CANVAS)
        self._highlight_on = highlight
        self._jobs: dict[str, str] = {}
        self.font = font
        self.grid_rowconfigure(0, weight=1)
        self.grid_columnconfigure(1, weight=1)

        self.gutter = tk.Canvas(self, width=44, height=1, bg=T.BG_PANEL, highlightthickness=0, bd=0)
        self.gutter.grid(row=0, column=0, sticky="ns")
        # width/height 1: the panel decides the size, never the text widget
        self.text = tk.Text(self, width=1, height=1, wrap="none", bd=0, highlightthickness=0, undo=editable,
                            maxundo=-1, autoseparators=True, bg=T.BG_CANVAS, fg=T.TEXT, insertbackground=T.TEXT,
                            selectbackground="#2b4a7d", selectforeground=T.TEXT, inactiveselectbackground="#24344f",
                            font=font, padx=8, pady=4, spacing1=1, spacing3=1)
        self.text.grid(row=0, column=1, sticky="nsew")
        bars = dict(fg_color=T.BG_CANVAS, button_color=T.BORDER, button_hover_color=T.TEXT_FAINT)
        self._vbar = ctk.CTkScrollbar(self, width=13, height=20, command=self.text.yview, **bars)
        self._vbar.grid(row=0, column=2, sticky="ns")
        self._hbar = ctk.CTkScrollbar(self, width=20, height=13, orientation="horizontal",
                                      command=self.text.xview, **bars)
        self._hbar.grid(row=1, column=1, sticky="ew")
        self.text.configure(yscrollcommand=self._on_yscroll, xscrollcommand=self._on_xscroll)

        self.text.tag_configure("line", background="#111829")
        for tok, color in _TOKEN_COLORS.items():
            self.text.tag_configure(str(tok), foreground=color)
        self.text.tag_configure("find", background="#5b4a1f")
        self.text.tag_configure("errline", background="#4a1f28")
        self.text.tag_configure("err", foreground="#ff8a8a")
        self.text.tag_configure("link", foreground="#82aaff", underline=True)
        self.text.tag_configure("note", foreground=T.TEXT_DIM)
        self.text.tag_raise("sel")

        for seq in ("<KeyRelease>", "<ButtonRelease-1>"):
            self.text.bind(seq, lambda e: self._later("cursor", 1, self._mark_line), add="+")
        self.text.bind("<Configure>", lambda e: self._later("gutter", 1, self._draw_gutter), add="+")
        self.gutter.bind("<MouseWheel>", lambda e: self.text.yview_scroll(-3 if e.delta > 0 else 3, "units"))
        if editable:
            self.text.bind("<Tab>", self._indent)
            self.text.bind("<Shift-Tab>", self._dedent)
            self.text.bind("<Return>", self._newline)
            self.text.bind("<BackSpace>", self._smart_backspace)
            self.text.bind("<Control-slash>", self._toggle_comment)
        else:                                   # selectable and focusable, not editable
            self.text.bind("<Key>", self._read_only)
            for seq in ("<<Paste>>", "<<Cut>>"):
                self.text.bind(seq, lambda e: "break")

    def _later(self, name, ms, fn):
        if name in self._jobs:
            self.after_cancel(self._jobs[name])

        def run():
            self._jobs.pop(name, None)
            fn()
        self._jobs[name] = self.after(ms, run)

    @staticmethod
    def _read_only(event):
        navigation = event.keysym in ("Up", "Down", "Left", "Right", "Prior", "Next", "Home", "End")
        return None if navigation or event.state & 0x0004 and event.keysym.lower() in "acf" else "break"

    # --- content ---------------------------------------------------------
    def get(self) -> str:
        return self.text.get("1.0", "end-1c")

    def set(self, code: str):
        """Replace the content, keeping the scroll position."""
        if code == self.get():
            return
        top = self.text.yview()[0]
        self.text.delete("1.0", "end")
        self.text.insert("1.0", code)
        self.text.edit_reset()                  # undo must not bring back other content
        self.text.mark_set("insert", "1.0")
        self.text.yview_moveto(top)
        self.refresh()

    def refresh(self):
        if self._highlight_on:
            self.highlight()
        self._mark_line()
        self._later("gutter", 1, self._draw_gutter)

    def highlight(self):
        ranges: dict[str, list] = {}
        line, col = 1, 0
        for tok, val in _LEXER.get_tokens(self.get()):
            start = f"{line}.{col}"
            newlines = val.count("\n")
            if newlines:
                line, col = line + newlines, len(val) - val.rindex("\n") - 1
            else:
                col += len(val)
            while tok is not Token and tok not in _TOKEN_COLORS:
                tok = tok.parent
            if tok is not Token:
                ranges.setdefault(str(tok), []).extend((start, f"{line}.{col}"))
        for tok in _TOKEN_COLORS:
            tag = str(tok)
            self.text.tag_remove(tag, "1.0", "end")
            if tag in ranges:
                self.text.tag_add(tag, *ranges[tag])

    def goto(self, lineno: int, tag="find"):
        self.text.mark_set("insert", f"{lineno}.0")
        self.text.tag_remove(tag, "1.0", "end")
        self.text.tag_add(tag, f"{lineno}.0", f"{lineno + 1}.0")
        self.text.see(f"{lineno}.0")
        self._mark_line()
        self.text.focus_set()

    # --- gutter and scrolling --------------------------------------------
    def _on_yscroll(self, first, last):
        self._vbar.set(first, last)
        self._later("gutter", 1, self._draw_gutter)

    def _on_xscroll(self, first, last):
        self._hbar.set(first, last)
        if float(first) <= 0 and float(last) >= 1:
            self._hbar.grid_remove()
        else:
            self._hbar.grid()

    def _mark_line(self):
        self.text.tag_remove("line", "1.0", "end")
        self.text.tag_add("line", "insert linestart", "insert lineend+1c")
        self._draw_gutter()

    def _draw_gutter(self):
        total = int(self.text.index("end-1c").split(".")[0])
        width = self.font.measure("0") * max(3, len(str(total))) + 16
        if int(self.gutter["width"]) != width:
            self.gutter.configure(width=width)
        self.gutter.delete("all")
        current = int(self.text.index("insert").split(".")[0])
        index = self.text.index("@0,0")
        while True:
            info = self.text.dlineinfo(index)
            if info is None:
                break
            n = int(index.split(".")[0])
            self.gutter.create_text(width - 8, info[1] + 1, anchor="ne", text=n, font=self.font,
                                    fill=T.TEXT if n == current else T.TEXT_FAINT)
            if n >= total:
                break
            index = f"{n + 1}.0"

    # --- typing helpers --------------------------------------------------
    def _selected_lines(self):
        if self.text.tag_ranges("sel"):
            first = int(self.text.index("sel.first").split(".")[0])
            last = int(self.text.index("sel.last-1c").split(".")[0])
        else:
            first = last = int(self.text.index("insert").split(".")[0])
        return range(first, last + 1)

    def _indent(self, _e):
        if self.text.tag_ranges("sel"):
            for n in self._selected_lines():
                self.text.insert(f"{n}.0", "    ")
        else:
            col = int(self.text.index("insert").split(".")[1])
            self.text.insert("insert", " " * (4 - col % 4))
        return "break"

    def _dedent(self, _e):
        for n in self._selected_lines():
            lead = self.text.get(f"{n}.0", f"{n}.4")
            self.text.delete(f"{n}.0", f"{n}.{len(lead) - len(lead.lstrip(' '))}")
        return "break"

    def _newline(self, _e):
        if self.text.tag_ranges("sel"):
            self.text.delete("sel.first", "sel.last")
        before = self.text.get("insert linestart", "insert")
        indent = before[:len(before) - len(before.lstrip())]
        if before.rstrip().endswith(":"):
            indent += "    "
        self.text.insert("insert", "\n" + indent)
        self.text.see("insert")
        return "break"

    def _smart_backspace(self, _e):
        before = self.text.get("insert linestart", "insert")
        if not self.text.tag_ranges("sel") and before and not before.strip(" ") and len(before) % 4 == 0:
            self.text.delete("insert-4c", "insert")
            return "break"

    def _toggle_comment(self, _e):
        lines = [n for n in self._selected_lines() if self.text.get(f"{n}.0", f"{n}.end").strip()]
        commented = all(self.text.get(f"{n}.0", f"{n}.end").lstrip().startswith("#") for n in lines)
        for n in lines:
            src = self.text.get(f"{n}.0", f"{n}.end")
            at = len(src) - len(src.lstrip())
            if commented:
                self.text.delete(f"{n}.{at}", f"{n}.{at + (2 if src[at:at + 2] == '# ' else 1)}")
            else:
                self.text.insert(f"{n}.{at}", "# ")
        return "break"


class CodeEditor(ctk.CTkFrame):
    TABS = {"generated": "Generated UI", "custom": "Custom Code", "output": "Output"}

    def __init__(self, master, app):
        super().__init__(master, fg_color=T.BG_PANEL, corner_radius=0)
        self.app = app
        self._mode = None
        self._ac_popup = self._ac_list = None
        self._ac_word = ""
        self._err_line = None
        self._defs = []
        self._line_map: dict[int, int] = {}
        self._loading = False
        self._intel_job = None
        self._read_job = None
        self._is_program = False
        self.font = tkfont.Font(family=T.MONO_FAMILY, size=11)

        self._build_header()
        self._build_notice()
        self._holder = holder = tk.Frame(self, bg=T.BG_CANVAS)
        holder.pack(fill="both", expand=True, padx=1, pady=(3, 1))
        holder.grid_rowconfigure(0, weight=1)
        holder.grid_columnconfigure(0, weight=1)
        self.views = {
            "generated": CodeView(holder, self.font),
            "custom": CodeView(holder, self.font, editable=True),
            "output": CodeView(holder, self.font, highlight=False),
        }
        for view in self.views.values():
            view.text.bind("<Control-f>", self._focus_find)
            view.text.bind("<Control-MouseWheel>", lambda e: self.change_font(1 if e.delta > 0 else -1))
            view.text.bind("<Control-equal>", lambda e: self.change_font(1))
            view.text.bind("<Control-minus>", lambda e: self.change_font(-1))
        custom = self.views["custom"].text
        custom.bind("<<Modified>>", self._on_modified)
        custom.bind("<<Paste>>", lambda e: self.after_idle(self._after_paste), add="+")
        custom.bind("<KeyRelease>", self._maybe_autocomplete, add="+")
        custom.bind("<FocusOut>", lambda e: self.after(150, self._hide_ac_if_left))
        custom.bind("<ButtonPress-1>", lambda e: self._hide_ac(), add="+")
        # runs before the editing keys above, so the popup can claim them
        custom.bindtags(("VctsCompletion",) + custom.bindtags())
        custom.bind_class("VctsCompletion", "<KeyPress>", self._ac_key)
        self.views["output"].text.tag_bind("link", "<Button-1>", self._open_trace)

        self.load_project()
        self._set_mode("generated")

    @property
    def text(self):
        """The text widget of the visible tab."""
        return self.views[self._mode].text

    # --- header ----------------------------------------------------------
    def _build_header(self):
        bar = ctk.CTkFrame(self, fg_color="transparent", height=32)
        bar.pack(fill="x", padx=T.PAD, pady=(4, 0))
        small = dict(height=26, corner_radius=6, font=(T.FONT_FAMILY, 11), text_color=T.TEXT)
        quiet = dict(small, fg_color=T.BG_ELEV, hover_color=T.BORDER)
        self.tabs = {}
        for mode, label in self.TABS.items():
            self.tabs[mode] = ctk.CTkButton(bar, text=label, width=90, command=lambda m=mode: self._set_mode(m), **small)
            self.tabs[mode].pack(side="left", padx=(0, 4))

        self.max_btn = ctk.CTkButton(bar, text="⛶", width=28, command=self.app.toggle_editor_maximized, **quiet)
        self.max_btn.pack(side="right")
        self.find_entry = ctk.CTkEntry(bar, placeholder_text="Find…", width=110, height=26, fg_color=T.BG_ELEV,
                                       border_color=T.BORDER, text_color=T.TEXT, font=(T.FONT_FAMILY, 11))
        self.find_entry.pack(side="right", padx=4)
        self.find_entry.bind("<Return>", lambda e: self._find(1))
        self.find_entry.bind("<Shift-Return>", lambda e: self._find(-1))
        self.find_entry.bind("<Escape>", lambda e: self.text.focus_set())
        ctk.CTkButton(bar, text="Copy", width=46, command=self._copy_all, **quiet).pack(side="right")

        # tools for the Custom Code tab only
        self.tools = ctk.CTkFrame(bar, fg_color="transparent")
        menu = dict(height=26, fg_color=T.BG_ELEV, button_color=T.BORDER, button_hover_color=T.TEXT_FAINT,
                    text_color=T.TEXT, font=(T.FONT_FAMILY, 11))
        self.jump_menu = ctk.CTkOptionMenu(self.tools, values=["Jump to…"], width=96, command=self._jump_to_def, **menu)
        self.jump_menu.pack(side="left", padx=(6, 4))
        self.snippet_menu = ctk.CTkOptionMenu(self.tools, values=list(C.SNIPPETS), width=96,
                                              command=self._insert_snippet, **menu)
        self.snippet_menu.set("+ Snippet")
        self.snippet_menu.pack(side="left")

    def _build_notice(self):
        """A line under the code for problems, with the button that moves widgets to the design."""
        self.notice = ctk.CTkFrame(self, fg_color=T.BG_ELEV, corner_radius=0, height=30)
        self.move_btn = ctk.CTkButton(self.notice, text="", height=22, corner_radius=6, font=(T.FONT_FAMILY, 11),
                                      fg_color=T.ACCENT, hover_color=T.ACCENT_HOVER, command=self.app.move_code_to_design)
        self.err_label = ctk.CTkLabel(self.notice, text="", anchor="w", cursor="hand2", font=(T.FONT_FAMILY, 11))
        self.err_label.bind("<Button-1>", lambda e: self._err_line and self.views["custom"].goto(self._err_line, "errline"))

    def _show_notice(self):
        text, button = self.err_label.cget("text"), self.move_btn.cget("text")
        if self._mode != "custom" or not (text or button):
            self.notice.pack_forget()
            return
        self.move_btn.pack(side="right", padx=6, pady=4) if button else self.move_btn.pack_forget()
        self.err_label.pack_forget()
        self.err_label.pack(side="left", fill="x", expand=True, padx=8)
        self.notice.pack(side="bottom", fill="x", padx=1, before=self._holder)

    def _set_mode(self, mode):
        self._hide_ac()
        self._mode = mode
        for name, button in self.tabs.items():
            on = name == mode
            button.configure(fg_color=T.ACCENT if on else T.BG_ELEV, hover_color=T.ACCENT_HOVER if on else T.BORDER)
            self.views[name].grid(row=0, column=0, sticky="nsew") if on else self.views[name].grid_remove()
        self.tools.pack(side="left") if mode == "custom" else self.tools.pack_forget()
        self._show_notice()
        self.refresh_generated()

    def change_font(self, step):
        self.font.configure(size=min(28, max(7, self.font.cget("size") + step)))
        for view in self.views.values():
            view.refresh()
        return "break"

    # --- content ---------------------------------------------------------
    def load_project(self):
        """Show the current model's code (call whenever the model is swapped)."""
        self._loading = True
        self.views["custom"].set(self.app.model.custom_code or _PLACEHOLDER)
        self.views["custom"].text.edit_modified(False)
        self._loading = False
        self._refresh_intel()

    def sync_custom(self):
        """Show code that changed outside the editor (moving widgets, undo, redo)."""
        self._on_modified()                     # typing not stored yet always wins
        shown = self.views["custom"].get()
        if self.app.model.custom_code != ("" if shown.strip() == _PLACEHOLDER.strip() else shown):
            self.load_project()
        elif self._is_program != (self.app.model.source is not None):
            self._refresh_intel()               # the same text now has other rules

    def refresh_generated(self):
        if self._mode != "generated":           # regenerated when the tab is opened
            return
        try:
            src = generate_ui(self.app.model, self.app.registry)
        except Exception as e:
            src = f"# Code generation failed: {e}\n"
        self.views["generated"].set(src)

    def store_typing(self):
        """Put text that Tk has not reported yet into the model."""
        self._on_modified()

    def _read_typing(self):
        """Typing paused: an imported program is read again."""
        self._read_job = None
        if self.app.canvas_panel._op:           # not in the middle of a drag
            self._read_job = self.after(300, self._read_typing)
        elif self.app.model.source is not None:
            self.app.read_typing()

    def _on_modified(self, _event=None):
        view = self.views["custom"]
        if not view.text.edit_modified():
            return
        view.text.edit_modified(False)
        if self._loading:
            return
        code = view.get()
        self.app.model.custom_code = "" if code.strip() == _PLACEHOLDER.strip() else code
        view.text.tag_remove("errline", "1.0", "end")
        if self._intel_job:
            self.after_cancel(self._intel_job)
        self._intel_job = self.after(120, self._refresh_intel)
        if self._read_job:
            self.after_cancel(self._read_job)
        self._read_job = self.after(800, self._read_typing) if self.app.model.source is not None else None

    def _refresh_intel(self):
        self._intel_job = None
        view = self.views["custom"]
        view.refresh()
        code = view.get()
        self._is_program = self.app.model.source is not None
        found = self.app.code_problems(code)
        err = found[0] if found else None
        if not C.syntax_error(code):                             # keep the last good list while typing
            self._defs = C.list_defs(code)
            self.jump_menu.configure(values=[f"{name}  (line {ln})" for name, ln in self._defs] or ["No functions yet"])
        self.jump_menu.set("Jump to…")
        self._err_line = err[0] if err else None
        self._check_widgets(code, err)
        self.app.update_title()

    def _check_widgets(self, code, err):
        """Offer to move widget code to the design, or say why that is not possible."""
        text, button, color = f"⚠ line {err[0]}: {err[1]}" if err else "", "", T.DANGER
        if self.app.model.source is None and ("CTk" in code or "mainloop" in code):
            try:
                plan = code_sync.extract(code, self.app.registry)
            except code_sync.CodeSyncError as e:        # only a problem if the code cannot stay as it is
                if err:
                    self._err_line, text = e.line, f"⚠ {e}"
            except (SyntaxError, RecursionError):
                pass
            else:
                count = len(plan.nodes)
                if count or plan.own_window:
                    button = f"Move {count} widget{'s' * (count != 1)} to the design"
                if count and not err:
                    text, color = "This code creates widgets that the canvas does not show.", T.TEXT_DIM
        self.err_label.configure(text=text, text_color=color)
        self.move_btn.configure(text=button)
        self._show_notice()

    def _after_paste(self):
        """Pasted widgets go straight to the canvas (undoable)."""
        self._on_modified()
        if self._intel_job:
            self.after_cancel(self._intel_job)
        self._refresh_intel()
        if self.app.model.source is not None:
            self.app.read_typing()
        elif self.move_btn.cget("text"):
            self.app.move_code_to_design()

    def _jump_to_def(self, value):
        self.jump_menu.set("Jump to…")
        for name, ln in self._defs:
            if value == f"{name}  (line {ln})":
                self.goto_line(ln)

    def _insert_snippet(self, value):
        self.snippet_menu.set("+ Snippet")
        text = self.views["custom"].text
        # a snippet is a whole function: never drop it into the middle of a line
        text.insert("insert lineend", "\n\n" + C.SNIPPETS[value])
        text.see("insert")
        text.focus_set()

    def goto_line(self, lineno, error=False):
        self._set_mode("custom")
        self.views["custom"].goto(int(lineno), "errline" if error else "find")

    # --- preview output --------------------------------------------------
    def clear_output(self, line_map):
        self._line_map = line_map
        self.views["output"].set("")

    def append_output(self, chunks):
        """Append ``(kind, text)`` pairs; tracebacks into custom code are links."""
        text = self.views["output"].text
        at_end = text.yview()[1] >= 0.999
        for kind, chunk in chunks:
            m = _TRACE.search(chunk) if kind == "err" else None
            line = self._line_map.get(int(m.group(1))) if m else None
            if line:
                text.insert("end", f"  Custom Code, line {line}\n", ("err", "link", f"goto:{line}"))
            else:
                text.insert("end", chunk, kind)
        if at_end:
            text.see("end")
        self.views["output"]._later("gutter", 1, self.views["output"]._draw_gutter)

    def _open_trace(self, event):
        text = self.views["output"].text
        for tag in text.tag_names(f"@{event.x},{event.y}"):
            if tag.startswith("goto:"):
                self.goto_line(tag[5:], error=True)
        return "break"

    # --- find / copy -----------------------------------------------------
    def _focus_find(self, _event=None):
        self.find_entry.focus_set()
        self.find_entry.select_range(0, "end")
        return "break"

    def _find(self, direction):
        term, text = self.find_entry.get(), self.text
        text.tag_remove("find", "1.0", "end")
        if not term:
            return
        pos = text.search(term, "1.0", nocase=True, stopindex="end")
        while pos:                              # mark every match
            text.tag_add("find", pos, f"{pos}+{len(term)}c")
            pos = text.search(term, f"{pos}+{len(term)}c", nocase=True, stopindex="end")
        start = "insert" if direction > 0 else f"insert-{len(term)}c"
        pos = text.search(term, start, nocase=True, backwards=direction < 0)
        if not pos:
            self.app.set_status(f"“{term}” not found")
            return
        text.tag_remove("sel", "1.0", "end")
        text.tag_add("sel", pos, f"{pos}+{len(term)}c")
        text.mark_set("insert", f"{pos}+{len(term)}c")
        text.see(pos)

    def _copy_all(self):
        self.clipboard_clear()
        self.clipboard_append(self.views[self._mode].get())
        self.app.set_status("Copied to clipboard")

    # --- autocomplete ----------------------------------------------------
    def _maybe_autocomplete(self, event):
        if event.keysym in ("Up", "Down", "Return", "Tab", "Escape") or len(event.keysym) > 1 and \
                event.keysym not in ("period", "underscore", "BackSpace") or event.state & 0x0004:
            if event.keysym in ("Left", "Right", "Home", "End", "space"):
                self._hide_ac()
            return
        text = self.views["custom"].text
        before = text.get("insert linestart", "insert")
        word, on_self = C.current_word(before), C.after_self_dot(before)
        if not word and not on_self or "#" in before:
            return self._hide_ac()
        root = self.app.model.root_id
        names = [n.name for n in self.app.model.nodes.values() if n.id != root]
        matches = C.completions(word, names if on_self else (), [n for n, _ in self._defs], on_self)[:8]
        self._show_ac(matches, word) if matches else self._hide_ac()

    def _show_ac(self, matches, word):
        self._hide_ac()
        text = self.views["custom"].text
        bbox = text.bbox("insert")
        if not bbox:
            return
        self._ac_word = word
        self._ac_popup = pop = tk.Toplevel(self)
        pop.overrideredirect(True)
        pop.attributes("-topmost", True)
        pop.geometry(f"+{text.winfo_rootx() + bbox[0]}+{text.winfo_rooty() + bbox[1] + bbox[3] + 2}")
        self._ac_list = lb = tk.Listbox(
            pop, height=len(matches), width=max(16, max(map(len, matches)) + 2), bg=T.BG_ELEV, fg=T.TEXT,
            selectbackground=T.ACCENT, bd=0, font=self.font, activestyle="none", takefocus=0, exportselection=False,
            highlightthickness=1, highlightbackground=T.BORDER)
        lb.insert("end", *matches)
        lb.selection_set(0)
        lb.pack()
        lb.bind("<ButtonRelease-1>", lambda e: self._apply_ac())

    def _ac_key(self, event):
        """Keys the open popup claims before the editor sees them."""
        if self._ac_popup is None:
            return None
        if event.keysym in ("Up", "Down"):
            index = self._ac_list.curselection()[0] + (1 if event.keysym == "Down" else -1)
            index = max(0, min(self._ac_list.size() - 1, index))
            self._ac_list.selection_clear(0, "end")
            self._ac_list.selection_set(index)
            return "break"
        if event.keysym in ("Return", "Tab"):
            self._apply_ac()
            return "break"
        if event.keysym == "Escape":
            self._hide_ac()
            return "break"
        return None

    def _apply_ac(self):
        choice = self._ac_list.get(self._ac_list.curselection()[0])
        text = self.views["custom"].text
        text.delete(f"insert-{len(self._ac_word)}c", "insert")
        text.insert("insert", choice)
        self._hide_ac()
        text.focus_set()

    def _hide_ac_if_left(self):
        if self._ac_popup is not None and self.focus_get() is not self.views["custom"].text:
            self._hide_ac()

    def _hide_ac(self):
        if self._ac_popup is not None:
            self._ac_popup.destroy()
        self._ac_popup = self._ac_list = None
