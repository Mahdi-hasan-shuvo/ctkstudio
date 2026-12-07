"""Left sidebar: the palette of draggable widgets, grouped by category."""
from __future__ import annotations

import customtkinter as ctk

from visual_customtkinter_studio import theme as T
from visual_customtkinter_studio.core import component_store

_ICONS = {
    "Frame": "▭", "Label": "T", "Button": "⬛", "Entry": "▭", "Textbox": "☰",
    "Checkbox": "☑", "RadioButton": "◉", "Switch": "⬤", "Slider": "⬌",
    "ProgressBar": "▰",
}


class WidgetLibrary(ctk.CTkFrame):
    def __init__(self, master, registry, on_begin_drag=None, on_add=None,
                 on_save_component=None):
        super().__init__(master, fg_color=T.BG_PANEL, corner_radius=0, width=210)
        self.grid_propagate(False)
        self.registry = registry
        self.on_begin_drag = on_begin_drag or (lambda t, e: None)
        self.on_add = on_add or (lambda t: None)
        self.on_save_component = on_save_component or (lambda: None)
        self._build()

    def _build(self):
        header = ctk.CTkLabel(self, text="  WIDGETS", anchor="w",
                              text_color=T.TEXT_DIM, font=(T.FONT_FAMILY, 11, "bold"))
        header.pack(fill="x", pady=(T.PAD, T.PAD_S), padx=T.PAD)

        self._scroll = ctk.CTkScrollableFrame(self, fg_color="transparent")
        self._scroll.pack(fill="both", expand=True, padx=T.PAD_S, pady=(0, T.PAD))

        for category, types in self.registry.categories().items():
            ctk.CTkLabel(self._scroll, text=category.upper(), anchor="w",
                         text_color=T.TEXT_FAINT, font=(T.FONT_FAMILY, 10, "bold")
                         ).pack(fill="x", pady=(T.PAD, 2), padx=4)
            for t in types:
                self._item(self._scroll, t)

        self._custom_section = ctk.CTkFrame(self._scroll, fg_color="transparent")
        self._custom_section.pack(fill="x")
        self.refresh_components()

    def refresh_components(self):
        for w in self._custom_section.winfo_children():
            w.destroy()
        ctk.CTkLabel(self._custom_section, text="CUSTOM", anchor="w",
                     text_color=T.TEXT_FAINT, font=(T.FONT_FAMILY, 10, "bold")
                     ).pack(fill="x", pady=(T.PAD, 2), padx=4)
        try:
            names = component_store.list_components()
        except Exception:
            names = []
        if not names:
            ctk.CTkLabel(self._custom_section, text="Select a widget → Save as component",
                         anchor="w", text_color=T.TEXT_FAINT, font=(T.FONT_FAMILY, 9),
                         wraplength=180, justify="left").pack(fill="x", padx=6, pady=2)
        for name in names:
            self._item(self._custom_section, name, component=True)
        ctk.CTkButton(self._custom_section, text="★ Save selection", height=28,
                      corner_radius=T.RADIUS, fg_color=T.BG_ELEV, hover_color=T.BORDER,
                      font=(T.FONT_FAMILY, 11), command=lambda: self.on_save_component()
                      ).pack(fill="x", pady=(6, 2), padx=2)

    def _item(self, parent, type_key, component=False):
        token = f"@component:{type_key}" if component else type_key
        row = ctk.CTkFrame(parent, fg_color=T.BG_ELEV, corner_radius=T.RADIUS, height=38)
        row.pack(fill="x", pady=3, padx=2)
        row.pack_propagate(False)
        icon = ctk.CTkLabel(row, text="★" if component else _ICONS.get(type_key, "▭"), width=24,
                            text_color=T.SUCCESS if component else T.ACCENT, font=(T.FONT_FAMILY, 14))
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
            self.on_begin_drag(token, e)

        def dbl(_e):
            self.on_add(token)

        for w in (row, icon, name):
            w.bind("<Enter>", enter)
            w.bind("<Leave>", leave)
            w.bind("<ButtonPress-1>", press)
            w.bind("<Double-Button-1>", dbl)
            try:
                w.configure(cursor="hand2")
            except Exception:
                pass
