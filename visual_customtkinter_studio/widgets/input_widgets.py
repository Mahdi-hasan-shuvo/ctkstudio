"""Registry entries for input widgets (V2).

Simple ones map to a real CTk class and use the generic render/code-gen path.
``FilePicker`` and ``FolderPicker`` are *composite* (an entry + a Browse button
plus a generated browse handler) and are built by ``widgets/composite.py``.
"""
from __future__ import annotations

from visual_customtkinter_studio.core.widget_registry import (
    prop_field, _appearance, _font, _state,
)


def register_all(reg):
    # ComboBox / Dropdown ---------------------------------------------------
    reg.register(
        "ComboBox", "CTkComboBox", (160, 32),
        defaults={"values": "Option 1, Option 2, Option 3"},
        prop_schema=[
            prop_field("values", "Items (comma-sep)", "text", widget_specific=True),
            *_appearance(include_text_color=True),
            *_state(),
        ],
        category="Input",
    )

    for kind, cls, width, extra in (("OptionMenu", "CTkOptionMenu", 160, {}),
                                    ("SegmentedButton", "CTkSegmentedButton", 220, {"dynamic_resizing": False})):
        reg.register(
            kind, cls, (width, 32),
            defaults={"values": "Option 1, Option 2, Option 3", **extra},
            prop_schema=[
                prop_field("values", "Items (comma-sep)", "text", widget_specific=True),
                prop_field("command", "Command", "text", widget_specific=True),
                *_appearance(include_border=False),
                *_font(),
                *_state(),
            ],
            category="Input",
        )

    # Search input ----------------------------------------------------------
    reg.register(
        "Search", "CTkEntry", (200, 32),
        defaults={"placeholder_text": "Search…"},
        prop_schema=[
            prop_field("placeholder_text", "Placeholder", "text", widget_specific=True),
            *_appearance(),
            *_state(),
        ],
        category="Input",
    )

    # Password input --------------------------------------------------------
    reg.register(
        "Password", "CTkEntry", (180, 32),
        defaults={"placeholder_text": "Password", "show": "•"},
        prop_schema=[
            prop_field("placeholder_text", "Placeholder", "text", widget_specific=True),
            prop_field("show", "Mask char", "text", widget_specific=True),
            *_appearance(),
            *_state(),
        ],
        category="Input",
    )

    # Number input ----------------------------------------------------------
    reg.register(
        "NumberInput", "CTkEntry", (120, 32),
        defaults={"placeholder_text": "0"},
        prop_schema=[
            prop_field("placeholder_text", "Placeholder", "text", widget_specific=True),
            *_appearance(),
            *_state(),
        ],
        category="Input",
    )

    # Date input ------------------------------------------------------------
    reg.register(
        "DateInput", "CTkEntry", (140, 32),
        defaults={"placeholder_text": "YYYY-MM-DD"},
        prop_schema=[
            prop_field("placeholder_text", "Placeholder", "text", widget_specific=True),
            *_appearance(),
            *_state(),
        ],
        category="Input",
    )

    # File picker (composite) ----------------------------------------------
    reg.register(
        "FilePicker", "CTkFrame", (260, 36),
        defaults={"placeholder_text": "No file selected", "button_text": "Browse",
                  "file_types": "All files:*.*", "multiple": False},
        prop_schema=[
            prop_field("placeholder_text", "Placeholder", "text", widget_specific=True),
            prop_field("button_text", "Button text", "text", widget_specific=True),
            prop_field("file_types", "File types", "text", widget_specific=True),
            prop_field("multiple", "Multiple files", "bool", widget_specific=True),
        ],
        category="Input",
    )

    # Folder picker (composite) --------------------------------------------
    reg.register(
        "FolderPicker", "CTkFrame", (260, 36),
        defaults={"placeholder_text": "No folder selected", "button_text": "Browse"},
        prop_schema=[
            prop_field("placeholder_text", "Placeholder", "text", widget_specific=True),
            prop_field("button_text", "Button text", "text", widget_specific=True),
        ],
        category="Input",
    )
