"""A tiny JSON Schema (draft 2020-12 subset) checker for the bundled event schemas.

It supports only the keywords the sunReeview schema files use, so the repository does
not need the ``jsonschema`` package. Unknown keywords (``x-*``, ``format``, ``title``)
are ignored.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

SCHEMA_DIR = Path(__file__).resolve().parents[2] / "src" / "sunreeview" / "schema"


def load(name: str) -> dict[str, Any]:
    data = json.loads((SCHEMA_DIR / name).read_text(encoding="utf-8"))
    assert isinstance(data, dict)
    return data


def _is_type(value: Any, name: str) -> bool:
    if name == "null":
        return value is None
    if name == "boolean":
        return isinstance(value, bool)
    if name == "integer":
        return isinstance(value, int) and not isinstance(value, bool)
    if name == "number":
        return isinstance(value, int | float) and not isinstance(value, bool)
    if name == "string":
        return isinstance(value, str)
    if name == "array":
        return isinstance(value, list)
    if name == "object":
        return isinstance(value, dict)
    raise AssertionError(name)


def _resolve(ref: str, base: str) -> tuple[dict[str, Any], str]:
    file_part, _, pointer = ref.partition("#")
    name = file_part or base
    node: Any = load(name)
    for token in [t for t in pointer.split("/") if t]:
        node = node[token]
    return node, name


def valid(value: Any, schema: Any, base: str = "event.schema.json") -> bool:
    """Return True when ``value`` satisfies ``schema`` (``base`` resolves relative $ref)."""
    if schema is True or schema == {}:
        return True
    if schema is False:
        return False
    if "$ref" in schema:
        target, name = _resolve(schema["$ref"], base)
        if not valid(value, target, name):
            return False
    if "const" in schema and not (
        value == schema["const"] and type(value) is type(schema["const"])
    ):
        return False
    if "enum" in schema and not any(
        value == option and type(value) is type(option) for option in schema["enum"]
    ):
        return False
    if "type" in schema:
        names = schema["type"] if isinstance(schema["type"], list) else [schema["type"]]
        if not any(_is_type(value, n) for n in names):
            return False
    if isinstance(value, str) and "pattern" in schema:
        if re.search(schema["pattern"], value) is None:
            return False
    if _is_type(value, "number"):
        if "minimum" in schema and value < schema["minimum"]:
            return False
        if "maximum" in schema and value > schema["maximum"]:
            return False
    if isinstance(value, list):
        if "minItems" in schema and len(value) < schema["minItems"]:
            return False
        if "maxItems" in schema and len(value) > schema["maxItems"]:
            return False
        if "items" in schema and not all(valid(x, schema["items"], base) for x in value):
            return False
    if isinstance(value, dict):
        for key in schema.get("required", []):
            if key not in value:
                return False
        props = schema.get("properties", {})
        for key, sub in props.items():
            if key in value and not valid(value[key], sub, base):
                return False
        if schema.get("additionalProperties") is False and set(value) - set(props):
            return False
        for key, needs in schema.get("dependentRequired", {}).items():
            if key in value and not all(n in value for n in needs):
                return False
    for sub in schema.get("allOf", []):
        if not valid(value, sub, base):
            return False
    if "anyOf" in schema and not any(valid(value, s, base) for s in schema["anyOf"]):
        return False
    if "oneOf" in schema and sum(valid(value, s, base) for s in schema["oneOf"]) != 1:
        return False
    if "not" in schema and valid(value, schema["not"], base):
        return False
    if "if" in schema:
        if valid(value, schema["if"], base):
            if "then" in schema and not valid(value, schema["then"], base):
                return False
        elif "else" in schema and not valid(value, schema["else"], base):
            return False
    return True
