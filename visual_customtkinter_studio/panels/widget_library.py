"""Left sidebar: the palette of draggable widgets, grouped by category."""
from __future__ import annotations

import customtkinter as ctk

from visual_customtkinter_studio import theme as T

_ICONS = {
    "Frame": "▭", "Label": "T", "Button": "⬛", "Entry": "▭", "Textbox": "☰",
    "Checkbox": "☑", "RadioButton": "◉", "Switch": "⬤", "Slider": "⬌",
    "ProgressBar": "▰",
}


class WidgetLibrary(ctk.CTkFrame):
    def __init__(self, master, registry, on_begin_drag=None, on_add=None):
        super().__init__(master, fg_color=T.BG_PANEL, corner_radius=0, width=210)
        self.grid_propagate(False)
        self.registry = registry
        self.on_begin_drag = on_begin_drag or (lambda t, e: None)
        self.on_add = on_add or (lambda t: None)
        self._build()

    def _build(self):
        header = ctk.CTkLabel(self, text="  WIDGETS", anchor="w",
                              text_color=T.TEXT_DIM, font=(T.FONT_FAMILY, 11, "bold"))
        header.pack(fill="x", pady=(T.PAD, T.PAD_S), padx=T.PAD)

        scroll = ctk.CTkScrollableFrame(self, fg_color="transparent")
        scroll.pack(fill="both", expand=True, padx=T.PAD_S, pady=(0, T.PAD))

        for category, types in self.registry.categories().items():
            ctk.CTkLabel(scroll, text=category.upper(), anchor="w",
                         text_color=T.TEXT_FAINT, font=(T.FONT_FAMILY, 10, "bold")
                         ).pack(fill="x", pady=(T.PAD, 2), padx=4)
            for t in types:
                self._item(scroll, t)

    def _item(self, parent, type_key):
        row = ctk.CTkFrame(parent, fg_color=T.BG_ELEV, corner_radius=T.RADIUS, height=38)
        row.pack(fill="x", pady=3, padx=2)
        row.pack_propagate(False)
        icon = ctk.CTkLabel(row, text=_ICONS.get(type_key, "▭"), width=24,
                            text_color=T.ACCENT, font=(T.FONT_FAMILY, 14))
        icon.pack(side="left", padx=(10, 4))
        name = ctk.CTkLabel(row, text=type_key, anchor="w",
                            text_color=T.TEXT, font=(T.FONT_FAMILY, 12))
        name.pack(side="left", fill="x", expand=True)

        # hover feedback
        def enter(_e):
            row.configure(fg_color=T.BORDER)

        def leave(_e):
            row.configure(fg_color=T.BG_ELEV)

        # press begins a drag; double-click adds to canvas centre
        def press(e):
            self.on_begin_drag(type_key, e)

        def dbl(_e):
            self.on_add(type_key)

        for w in (row, icon, name):
            w.bind("<Enter>", enter)
            w.bind("<Leave>", leave)
            w.bind("<ButtonPress-1>", press)
            w.bind("<Double-Button-1>", dbl)
            try:
                w.configure(cursor="hand2")
            except Exception:
                pass
