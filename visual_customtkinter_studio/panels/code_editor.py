"""Bottom panel: the integrated Python code editor.

Two views: **Generated UI** (read-only, live-regenerated from the design,
syntax-highlighted) and **Custom Code** (editable — the user's own methods,
loops, handlers). Custom code is stored on the model and injected into the
exported ``app.py`` user region, so it is never lost on regeneration. Includes
line numbers, Pygments highlighting, and a Find bar (Ctrl+F).
"""
from __future__ import annotations

import tkinter as tk

import customtkinter as ctk
from pygments import lex
from pygments.lexers import PythonLexer
from pygments.token import Token

from visual_customtkinter_studio import theme as T
from visual_customtkinter_studio.core.code_generator import generate_ui
from visual_customtkinter_studio.panels import completion as C

_TOKEN_COLORS = {
    Token.Keyword: "#c792ea",
    Token.Keyword.Namespace: "#c792ea",
    Token.Name.Builtin: "#ffcb6b",
    Token.Name.Function: "#82aaff",
    Token.Name.Class: "#82aaff",
    Token.Name.Decorator: "#ffcb6b",
    Token.String: "#c3e88d",
    Token.String.Doc: "#c3e88d",
    Token.Literal.String: "#c3e88d",
    Token.Number: "#f78c6c",
    Token.Comment: "#5b6579",
    Token.Comment.Single: "#5b6579",
    Token.Operator: "#89ddff",
}

_PLACEHOLDER = (
    "# Your custom Python lives here — methods, loops, handlers.\n"
    "# It becomes part of the exported app.py and is NEVER overwritten\n"
    "# when the UI is regenerated. Access widgets as self.<name>.\n"
    "#\n"
    "# Example:\n"
    "#   def submit(self):\n"
    "#       print(self.entry_1.get())\n\n"
)


class CodeEditor(ctk.CTkFrame):
    def __init__(self, master, app):
        super().__init__(master, fg_color=T.BG_PANEL, corner_radius=T.RADIUS,
                         border_width=1, border_color=T.BORDER, height=210)
        self.grid_propagate(False)
        self.app = app
        self._mode = "generated"
        self._ac_popup = None
        self._ac_list = None
        self._err_line = None

        self._build_header()
        self._build_text_area()
        self._configure_tags()
        self._set_mode("generated")

    # --- header / tabs ---------------------------------------------------
    def _build_header(self):
        bar = ctk.CTkFrame(self, fg_color="transparent", height=34)
        bar.pack(fill="x", padx=T.PAD, pady=(T.PAD_S, 0))

        self.tab_gen = ctk.CTkButton(bar, text="Generated UI", width=110, height=26,
                                     corner_radius=6, font=(T.FONT_FAMILY, 11),
                                     command=lambda: self._set_mode("generated"))
        self.tab_custom = ctk.CTkButton(bar, text="Custom Code", width=110, height=26,
                                        corner_radius=6, font=(T.FONT_FAMILY, 11),
                                        command=lambda: self._set_mode("custom"))
        self.tab_gen.pack(side="left", padx=(0, 4))
        self.tab_custom.pack(side="left")

        self.find_entry = ctk.CTkEntry(bar, placeholder_text="Find…", width=130, height=26,
                                       fg_color=T.BG_ELEV, border_color=T.BORDER,
                                       font=(T.FONT_FAMILY, 11))
        self.find_entry.pack(side="right")
        self.find_entry.bind("<Return>", lambda e: self._find_next())
        ctk.CTkButton(bar, text="Copy", width=52, height=26, corner_radius=6,
                      fg_color=T.BG_ELEV, hover_color=T.BORDER, font=(T.FONT_FAMILY, 11),
                      command=self._copy_all).pack(side="right", padx=6)

        # jump-to-def and snippet menus (act on custom code)
        self.jump_menu = ctk.CTkOptionMenu(bar, values=["Jump to…"], width=120, height=26,
                                           fg_color=T.BG_ELEV, button_color=T.BORDER,
                                           font=(T.FONT_FAMILY, 11), command=self._jump_to_def)
        self.jump_menu.pack(side="left", padx=(12, 4))
        self.snippet_menu = ctk.CTkOptionMenu(bar, values=["+ Snippet"] + list(C.SNIPPETS),
                                              width=110, height=26, fg_color=T.BG_ELEV,
                                              button_color=T.BORDER, font=(T.FONT_FAMILY, 11),
                                              command=self._insert_snippet)
        self.snippet_menu.pack(side="left")
        self.err_label = ctk.CTkLabel(bar, text="", text_color=T.DANGER, font=(T.FONT_FAMILY, 11))
        self.err_label.pack(side="left", padx=8)
        self.err_label.bind("<Button-1>", lambda e: self._goto_error())

    def _build_text_area(self):
        wrap = ctk.CTkFrame(self, fg_color=T.BG_CANVAS, corner_radius=6)
        wrap.pack(fill="both", expand=True, padx=T.PAD, pady=T.PAD_S)

        self.linenums = tk.Text(wrap, width=5, padx=6, takefocus=0, border=0,
                                background=T.BG_PANEL, foreground=T.TEXT_FAINT,
                                font=(T.MONO_FAMILY, 11), state="disabled", wrap="none")
        self.linenums.pack(side="left", fill="y")

        self.text = tk.Text(wrap, wrap="none", border=0, undo=True,
                            background=T.BG_CANVAS, foreground=T.TEXT,
                            insertbackground=T.TEXT, selectbackground=T.ACCENT,
                            font=(T.MONO_FAMILY, 11), padx=8, pady=4)
        self.text.pack(side="left", fill="both", expand=True)

        self.scroll = ctk.CTkScrollbar(wrap, command=self._yview)
        self.scroll.pack(side="right", fill="y")
        self.text.configure(yscrollcommand=self._on_yscroll)

        self.text.bind("<KeyPress>", self._ac_key)
        self.text.bind("<KeyRelease>", self._on_key)
        self.text.bind("<Control-f>", lambda e: (self.find_entry.focus_set(), "break"))
        self.text.bind("<FocusOut>", lambda e: self._hide_ac())

    def _configure_tags(self):
        for tok, color in _TOKEN_COLORS.items():
            self.text.tag_configure(str(tok), foreground=color)
        self.text.tag_configure("find", background="#4b5563")

    # --- scrolling sync --------------------------------------------------
    def _yview(self, *args):
        self.text.yview(*args)
        self.linenums.yview(*args)

    def _on_yscroll(self, first, last):
        self.scroll.set(first, last)
        self.linenums.yview_moveto(first)

    # --- mode ------------------------------------------------------------
    def _set_mode(self, mode):
        self._mode = mode
        active, inactive = (self.tab_gen, self.tab_custom) if mode == "generated" else (self.tab_custom, self.tab_gen)
        active.configure(fg_color=T.ACCENT, hover_color=T.ACCENT_HOVER)
        inactive.configure(fg_color=T.BG_ELEV, hover_color=T.BORDER)
        if mode == "generated":
            self.refresh_generated()
            self.text.configure(state="disabled")
        else:
            self.text.configure(state="normal")
            code = (self.app.model.custom_code or "").strip()
            self._load_text(code if code else _PLACEHOLDER)

    def refresh_generated(self):
        if self._mode != "generated":
            return
        try:
            src = generate_ui(self.app.model, self.app.registry)
        except Exception as e:
            src = f"# (code generation error: {e})\n"
        self.text.configure(state="normal")
        self._load_text(src)
        self.text.configure(state="disabled")

    # --- text helpers ----------------------------------------------------
    def _load_text(self, src):
        self.text.delete("1.0", "end")
        self.text.insert("1.0", src)
        self._highlight()
        self._update_linenumbers()

    def _on_key(self, event=None):
        if self._mode == "custom":
            code = self.text.get("1.0", "end-1c")
            self.app.model.custom_code = code
            self._highlight()
            self._refresh_intel(code)
            self._maybe_autocomplete(event)
        self._update_linenumbers()

    # --- code intelligence ------------------------------------------------
    def _widget_names(self):
        return [n.name for n in self.app.model.nodes.values() if n.name]

    def _refresh_intel(self, code):
        defs = C.list_defs(code)
        values = ["Jump to…"] + [f"{name}  (line {ln})" for name, ln in defs]
        self._defs = defs
        try:
            self.jump_menu.configure(values=values)
        except Exception:
            pass
        err = C.syntax_error(code)
        if err:
            self._err_line = err[0]
            self.err_label.configure(text=f"⚠ line {err[0]}: {err[1]}")
        else:
            self._err_line = None
            self.err_label.configure(text="")

    def _jump_to_def(self, value):
        if not value or value == "Jump to…":
            return
        for name, ln in getattr(self, "_defs", []):
            if value.startswith(name + "  "):
                self.goto_line(ln)
                break
        self.jump_menu.set("Jump to…")

    def _insert_snippet(self, value):
        if value in C.SNIPPETS:
            if self._mode != "custom":
                self._set_mode("custom")
            self.text.insert("insert", "\n" + C.SNIPPETS[value])
            self._on_key()
        self.snippet_menu.set("+ Snippet")

    def goto_line(self, lineno):
        if self._mode != "custom":
            self._set_mode("custom")
        self.text.mark_set("insert", f"{lineno}.0")
        self.text.see(f"{lineno}.0")
        self.text.tag_remove("find", "1.0", "end")
        self.text.tag_add("find", f"{lineno}.0", f"{lineno}.end")
        self.text.focus_set()

    def _goto_error(self):
        if self._err_line:
            self.goto_line(self._err_line)

    def show_error_line(self, lineno):
        """Called when the preview surfaces a runtime error (error navigation)."""
        try:
            self.goto_line(int(lineno))
        except (TypeError, ValueError):
            pass

    # --- autocomplete popup ----------------------------------------------
    def _maybe_autocomplete(self, event):
        if event is None or getattr(event, "keysym", "") in (
                "Up", "Down", "Left", "Right", "Return", "Tab", "Escape", "BackSpace",
                "Shift_L", "Shift_R", "Control_L", "Control_R"):
            if getattr(event, "keysym", "") in ("Escape",):
                self._hide_ac()
            return
        before = self.text.get("insert linestart", "insert")
        word = C.current_word(before)
        if len(word) < 1:
            self._hide_ac()
            return
        self_ctx = C.after_self_dot(before)
        matches = C.completions(word if not self_ctx else word,
                                widget_names=self._widget_names(),
                                code_names=[n for n, _ in getattr(self, "_defs", [])],
                                self_context=self_ctx)
        if self_ctx:
            matches = [m for m in self._widget_names() + [n for n, _ in getattr(self, "_defs", [])]
                       if m.startswith(word) and m != word]
        matches = matches[:8]
        if not matches:
            self._hide_ac()
            return
        self._show_ac(matches, word)

    def _show_ac(self, matches, word):
        self._hide_ac()
        try:
            bbox = self.text.bbox("insert")
        except Exception:
            bbox = None
        if not bbox:
            return
        bx, by, bw, bh = bbox
        x = self.text.winfo_rootx() + bx
        y = self.text.winfo_rooty() + by + bh
        pop = tk.Toplevel(self)
        pop.overrideredirect(True)
        pop.geometry(f"+{x}+{y}")
        lb = tk.Listbox(pop, height=min(len(matches), 8), background=T.BG_ELEV,
                        foreground=T.TEXT, selectbackground=T.ACCENT, borderwidth=0,
                        font=(T.MONO_FAMILY, 10), activestyle="none", highlightthickness=1,
                        highlightbackground=T.BORDER, width=max(16, max(len(m) for m in matches) + 2))
        for m in matches:
            lb.insert("end", m)
        lb.selection_set(0)
        lb.pack()
        lb.bind("<Double-Button-1>", lambda e: self._apply_ac(word))
        self._ac_popup = pop
        self._ac_list = lb
        self._ac_word = word

    def _ac_navigate(self, direction):
        if not self._ac_list:
            return False
        cur = self._ac_list.curselection()
        idx = (cur[0] if cur else 0) + direction
        idx = max(0, min(self._ac_list.size() - 1, idx))
        self._ac_list.selection_clear(0, "end")
        self._ac_list.selection_set(idx)
        self._ac_list.see(idx)
        return True

    def _apply_ac(self, word=None):
        if not self._ac_list:
            return False
        sel = self._ac_list.curselection()
        if not sel:
            return False
        choice = self._ac_list.get(sel[0])
        word = word or getattr(self, "_ac_word", "")
        self.text.delete(f"insert-{len(word)}c", "insert")
        self.text.insert("insert", choice)
        self._hide_ac()
        self._on_key()
        return True

    def _hide_ac(self):
        if self._ac_popup is not None:
            try:
                self._ac_popup.destroy()
            except Exception:
                pass
        self._ac_popup = None
        self._ac_list = None

    def _ac_key(self, event):
        """Handle Up/Down/Return/Tab/Escape while the popup is open."""
        if self._ac_popup is None:
            return None
        if event.keysym in ("Down",):
            self._ac_navigate(1); return "break"
        if event.keysym in ("Up",):
            self._ac_navigate(-1); return "break"
        if event.keysym in ("Return", "Tab"):
            if self._apply_ac():
                return "break"
        if event.keysym == "Escape":
            self._hide_ac(); return "break"
        return None

    def _highlight(self):
        for tok in _TOKEN_COLORS:
            self.text.tag_remove(str(tok), "1.0", "end")
        code = self.text.get("1.0", "end-1c")
        idx = "1.0"
        for tok, val in lex(code, PythonLexer()):
            if not val:
                continue
            end = self.text.index(f"{idx}+{len(val)}c")
            tag = self._tag_for(tok)
            if tag:
                self.text.tag_add(tag, idx, end)
            idx = end

    @staticmethod
    def _tag_for(tok):
        t = tok
        while t is not Token:
            if t in _TOKEN_COLORS:
                return str(t)
            t = t.parent
        return None

    def _update_linenumbers(self):
        n = int(self.text.index("end-1c").split(".")[0])
        self.linenums.configure(state="normal")
        self.linenums.delete("1.0", "end")
        self.linenums.insert("1.0", "\n".join(str(i) for i in range(1, n + 1)))
        self.linenums.configure(state="disabled")
        self.linenums.yview_moveto(self.text.yview()[0])

    # --- find ------------------------------------------------------------
    def _find_next(self):
        term = self.find_entry.get()
        self.text.tag_remove("find", "1.0", "end")
        if not term:
            return
        start = self.text.index("insert")
        pos = self.text.search(term, f"{start}+1c", nocase=True, stopindex="end")
        if not pos:
            pos = self.text.search(term, "1.0", nocase=True, stopindex="end")
        if pos:
            end = f"{pos}+{len(term)}c"
            self.text.tag_add("find", pos, end)
            self.text.mark_set("insert", end)
            self.text.see(pos)

    def _copy_all(self):
        self.clipboard_clear()
        self.clipboard_append(self.text.get("1.0", "end-1c"))
        self.app.set_status("Code copied to clipboard")
