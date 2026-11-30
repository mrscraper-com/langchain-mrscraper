"""Schema descriptions use the same standard as the CLI and SDKs."""

import json
from pathlib import Path
from typing import Optional

import pytest
from langchain_core.utils.function_calling import convert_to_openai_tool

from langchain_mrscraper.tools import TOOL_CLASSES

REFERENCE = json.loads(
    (Path(__file__).parents[2] / "docs/service-reference.json").read_text()
)
SERVICES = {
    service["name"].replace("-", "_"): service for service in REFERENCE["services"]
}
TYPES = {"string": str, "boolean": bool, "integer": int}


def snake_case(name):
    return "".join("_" + char.lower() if char.isupper() else char for char in name)


def reference_fields(service):
    """Return (snake_case name, parameter) pairs in the reference table order."""
    return [
        (snake_case(REFERENCE["parameters"][key]["name"]), REFERENCE["parameters"][key])
        for key in service["parameters"]
    ]


@pytest.mark.parametrize("cls", TOOL_CLASSES)
def test_standard_descriptions(cls):
    tool = cls()
    service = SERVICES[tool.sdk_method]
    assert tool.description == service["description"]
    fields = tool.args_schema.model_fields
    expected = reference_fields(service)
    # Only the reference parameters, in the reference table order.
    assert list(fields) == [name for name, _ in expected]
    for name, parameter in expected:
        field = fields[name]
        assert field.description == parameter["description"]
        assert field.is_required() == parameter["required"]
        if not parameter["required"]:
            assert field.default == parameter["default"]
        kind = TYPES[parameter["type"]]
        assert field.annotation in (kind, Optional[kind])


@pytest.mark.parametrize("cls", TOOL_CLASSES)
def test_model_facing_schema_uses_the_standard(cls):
    tool = cls()
    service = SERVICES[tool.sdk_method]
    function = convert_to_openai_tool(tool)["function"]
    assert function["name"] == tool.name
    assert function["description"] == service["description"]
    properties = function["parameters"].get("properties", {})
    expected = reference_fields(service)
    assert list(properties) == [name for name, _ in expected]
    for name, parameter in expected:
        assert properties[name]["description"] == parameter["description"]


@pytest.mark.parametrize("cls", TOOL_CLASSES)
def test_input_schema_uses_only_standard_texts(cls):
    tool = cls()
    service = SERVICES[tool.sdk_method]
    schema = tool.get_input_schema().model_json_schema()
    # An input model docstring would become this description.
    assert schema.get("description") in (None, service["description"])
    properties = schema.get("properties", {})
    expected = reference_fields(service)
    assert list(properties) == [name for name, _ in expected]
    for name, parameter in expected:
        assert properties[name]["description"] == parameter["description"]
