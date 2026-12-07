"""Registry entries for the 10 core (basic) widgets.

Every spec maps a type key to its real CustomTkinter class, a default canvas
size, default property values, and the editable property schema. Widget
properties here are real ``CTk*`` constructor kwargs (plus the three
``font_*`` fields the code generator folds into a ``CTkFont``) so the
generated code is valid CustomTkinter.
"""
from __future__ import annotations

from visual_customtkinter_studio.core.widget_registry import (
    prop_field, _appearance, _font, _state,
)


def register_all(reg):
    # Frame -----------------------------------------------------------------
    reg.register(
        "Frame", "CTkFrame", (200, 150),
        defaults={},
        prop_schema=_appearance(include_text_color=False),
        category="Basic",
    )

    # Label -----------------------------------------------------------------
    reg.register(
        "Label", "CTkLabel", (100, 28),
        defaults={"text": "Label"},
        prop_schema=[
            prop_field("text", "Text", "text", widget_specific=True),
            prop_field("anchor", "Anchor", "choice",
                       choices=["center", "w", "e", "n", "s"], widget_specific=True),
            *_appearance(),
            *_font(),
        ],
        category="Basic",
    )

    # Button ----------------------------------------------------------------
    reg.register(
        "Button", "CTkButton", (140, 32),
        defaults={"text": "Button"},
        prop_schema=[
            prop_field("text", "Text", "text", widget_specific=True),
            prop_field("command", "Command (method)", "text", widget_specific=True),
            prop_field("hover_color", "Hover color", "color", widget_specific=True),
            *_appearance(),
            *_font(),
            *_state(),
        ],
        category="Basic",
    )

    # Entry -----------------------------------------------------------------
    reg.register(
        "Entry", "CTkEntry", (160, 32),
        defaults={"placeholder_text": "Entry"},
        prop_schema=[
            prop_field("placeholder_text", "Placeholder", "text", widget_specific=True),
            prop_field("show", "Mask char (password)", "text", widget_specific=True),
            *_appearance(),
            *_font(),
            *_state(),
        ],
        category="Basic",
    )

    # Textbox ---------------------------------------------------------------
    reg.register(
        "Textbox", "CTkTextbox", (200, 120),
        defaults={},
        prop_schema=[
            *_appearance(),
            *_font(),
            *_state(),
        ],
        category="Basic",
    )

    # Checkbox --------------------------------------------------------------
    reg.register(
        "Checkbox", "CTkCheckBox", (120, 28),
        defaults={"text": "Checkbox"},
        prop_schema=[
            prop_field("text", "Text", "text", widget_specific=True),
            prop_field("fg_color", "Check color", "color"),
            prop_field("hover_color", "Hover color", "color", widget_specific=True),
            prop_field("text_color", "Text color", "color"),
            prop_field("corner_radius", "Corner radius", "int"),
            prop_field("border_width", "Border width", "int"),
            *_font(),
            *_state(),
        ],
        category="Basic",
    )

    # RadioButton -----------------------------------------------------------
    reg.register(
        "RadioButton", "CTkRadioButton", (120, 28),
        defaults={"text": "Option", "value": "1"},
        prop_schema=[
            prop_field("text", "Text", "text", widget_specific=True),
            prop_field("value", "Value", "text", widget_specific=True),
            prop_field("fg_color", "Dot color", "color"),
            prop_field("hover_color", "Hover color", "color", widget_specific=True),
            prop_field("text_color", "Text color", "color"),
            *_font(),
            *_state(),
        ],
        category="Basic",
    )

    # Switch ----------------------------------------------------------------
    reg.register(
        "Switch", "CTkSwitch", (100, 28),
        defaults={"text": "Switch"},
        prop_schema=[
            prop_field("text", "Text", "text", widget_specific=True),
            prop_field("fg_color", "Track color", "color"),
            prop_field("progress_color", "On color", "color", widget_specific=True),
            prop_field("text_color", "Text color", "color"),
            *_font(),
            *_state(),
        ],
        category="Basic",
    )

    # Slider ----------------------------------------------------------------
    reg.register(
        "Slider", "CTkSlider", (160, 20),
        defaults={"from_": 0, "to": 100},
        prop_schema=[
            prop_field("from_", "Minimum", "int", widget_specific=True),
            prop_field("to", "Maximum", "int", widget_specific=True),
            prop_field("number_of_steps", "Steps", "int", widget_specific=True),
            prop_field("fg_color", "Track color", "color"),
            prop_field("progress_color", "Progress color", "color", widget_specific=True),
            prop_field("button_color", "Handle color", "color", widget_specific=True),
            *_state(),
        ],
        category="Basic",
    )

    # ProgressBar -----------------------------------------------------------
    reg.register(
        "ProgressBar", "CTkProgressBar", (160, 16),
        defaults={},
        prop_schema=[
            prop_field("fg_color", "Track color", "color"),
            prop_field("progress_color", "Progress color", "color", widget_specific=True),
            prop_field("corner_radius", "Corner radius", "int"),
            prop_field("border_width", "Border width", "int"),
            *_state(),
        ],
        category="Basic",
    )
