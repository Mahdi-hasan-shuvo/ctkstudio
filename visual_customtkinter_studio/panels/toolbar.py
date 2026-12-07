"""Top toolbar: project actions, preview controls, export, theme, zoom."""
from __future__ import annotations

import customtkinter as ctk

from visual_customtkinter_studio import theme as T


class Toolbar(ctk.CTkFrame):
    def __init__(self, master, callbacks: dict):
        super().__init__(master, fg_color=T.BG_PANEL, corner_radius=0, height=52)
        self.grid_propagate(False)
        self.cb = callbacks
        self._build()

    def _btn(self, parent, text, key, danger=False, accent=False, width=78):
        fg = T.ACCENT if accent else (T.DANGER if danger else T.BG_ELEV)
        hover = T.ACCENT_HOVER if accent else (T.DANGER_HOVER if danger else T.BORDER)
        return ctk.CTkButton(
            parent, text=text, width=width, height=32, corner_radius=T.RADIUS,
            fg_color=fg, hover_color=hover, text_color=T.TEXT,
            font=(T.FONT_FAMILY, 12),
            command=lambda k=key: self.cb.get(k, lambda: None)(),
        )

    def _sep(self, parent):
        return ctk.CTkFrame(parent, width=1, height=28, fg_color=T.BORDER)

    def _build(self):
        bar = ctk.CTkFrame(self, fg_color="transparent")
        bar.pack(fill="both", expand=True, padx=T.PAD, pady=T.PAD_S + 2)

        # left: project group
        for text, key in [("New", "new"), ("Open", "open"), ("Save", "save"), ("Import", "import")]:
            self._btn(bar, text, key).pack(side="left", padx=2)
        self._sep(bar).pack(side="left", padx=6)

        self.undo_btn = self._btn(bar, "↶ Undo", "undo", width=74)
        self.undo_btn.pack(side="left", padx=2)
        self.redo_btn = self._btn(bar, "↷ Redo", "redo", width=74)
        self.redo_btn.pack(side="left", padx=2)
        self._sep(bar).pack(side="left", padx=6)

        self._btn(bar, "▶ Preview", "preview", accent=True, width=92).pack(side="left", padx=2)
        self._btn(bar, "■ Stop", "stop", danger=True, width=64).pack(side="left", padx=2)
        self._sep(bar).pack(side="left", padx=6)

        self._btn(bar, "Export .py", "export", width=90).pack(side="left", padx=2)
        self._btn(bar, "Export Project", "export_project", width=112).pack(side="left", padx=2)

        # right: zoom + theme
        self.theme_menu = ctk.CTkOptionMenu(
            bar, values=["Dark", "Light", "System"], width=92, height=32,
            fg_color=T.BG_ELEV, button_color=T.BORDER, button_hover_color=T.ACCENT,
            font=(T.FONT_FAMILY, 12), command=lambda v: self.cb.get("theme", lambda _v: None)(v),
        )
        self.theme_menu.pack(side="right", padx=2)
        ctk.CTkLabel(bar, text="Theme", text_color=T.TEXT_DIM, font=(T.FONT_FAMILY, 11)).pack(side="right", padx=(8, 2))

        self._btn(bar, "+", "zoom_in", width=34).pack(side="right", padx=2)
        self.zoom_label = ctk.CTkLabel(bar, text="100%", text_color=T.TEXT_DIM, width=46, font=(T.FONT_FAMILY, 12))
        self.zoom_label.pack(side="right", padx=2)
        self._btn(bar, "−", "zoom_out", width=34).pack(side="right", padx=2)

    def set_zoom(self, pct: int):
        self.zoom_label.configure(text=f"{pct}%")

    def set_undo_redo(self, can_undo: bool, can_redo: bool):
        self.undo_btn.configure(state="normal" if can_undo else "disabled")
        self.redo_btn.configure(state="normal" if can_redo else "disabled")
