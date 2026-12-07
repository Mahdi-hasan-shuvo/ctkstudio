"""Tests for the widget registry (Task 1)."""
from visual_customtkinter_studio.core.widget_registry import build_default_registry

CORE_TYPES = {
    "Frame", "Label", "Button", "Entry", "Textbox", "Checkbox",
    "RadioButton", "Switch", "Slider", "ProgressBar",
}


def test_registry_core_types_present():
    reg = build_default_registry()
    assert CORE_TYPES.issubset(set(reg.list_types()))


def test_button_spec_has_text_prop_and_ctk_class():
    spec = build_default_registry().get_spec("Button")
    assert spec["ctk_class"] == "CTkButton"
    assert any(f["key"] == "text" for f in spec["prop_schema"])
    assert spec["default_size"][0] > 0 and spec["default_size"][1] > 0


def test_every_core_type_has_ctk_class_and_schema():
    reg = build_default_registry()
    for t in CORE_TYPES:
        spec = reg.get_spec(t)
        assert spec["ctk_class"].startswith("CTk")
        assert isinstance(spec["prop_schema"], list) and len(spec["prop_schema"]) > 0
        # every prop field must carry the keys consumers rely on
        for field in spec["prop_schema"]:
            assert {"key", "label", "kind"}.issubset(field.keys())


def test_categories_group_types():
    cats = build_default_registry().categories()
    assert "Basic" in cats
    assert "Button" in cats["Basic"]


def test_unknown_type_raises():
    reg = build_default_registry()
    try:
        reg.get_spec("NoSuchWidget")
        assert False, "expected KeyError"
    except KeyError:
        pass
