"""Registry entries for advanced widgets (V2 phase 2).

Tabview and ScrollableFrame are real CTk containers (children live inside them;
Tabview children carry a ``geometry['slot']`` naming their tab). Table and
Navigation are data-driven composites built by ``widgets/composite.py``.
"""
from __future__ import annotations

from visual_customtkinter_studio.core.widget_registry import prop_field, _appearance


def register_all(reg):
    # ScrollableFrame (container) -------------------------------------------
    reg.register(
        "ScrollableFrame", "CTkScrollableFrame", (240, 220),
        defaults={"label_text": "Scrollable"},
        prop_schema=[
            prop_field("label_text", "Label", "text", widget_specific=True),
            *_appearance(include_text_color=False),
        ],
        category="Advanced",
    )

    # Tabview (container with named tab slots) ------------------------------
    reg.register(
        "Tabview", "CTkTabview", (320, 240),
        defaults={"tabs": "Tab 1, Tab 2"},
        prop_schema=[
            prop_field("tabs", "Tabs (comma-sep)", "text", widget_specific=True),
            *_appearance(include_text_color=False),
        ],
        category="Advanced",
    )

    # Table / data grid (composite) ----------------------------------------
    reg.register(
        "Table", "CTkFrame", (340, 160),
        defaults={"columns": "Name, Email, Role",
                  "rows": "Alice:alice@x.com:Admin | Bob:bob@y.com:User"},
        prop_schema=[
            prop_field("columns", "Columns (comma-sep)", "text", widget_specific=True),
            prop_field("rows", "Rows (col:col | row)", "text", widget_specific=True),
            *_appearance(include_text_color=False),
        ],
        category="Advanced",
    )

    # Navigation sidebar (composite) ---------------------------------------
    reg.register(
        "Navigation", "CTkFrame", (180, 320),
        defaults={"title": "Menu", "items": "Home, Profile, Settings"},
        prop_schema=[
            prop_field("title", "Title", "text", widget_specific=True),
            prop_field("items", "Items (comma-sep)", "text", widget_specific=True),
            *_appearance(include_text_color=False),
        ],
        category="Advanced",
    )
