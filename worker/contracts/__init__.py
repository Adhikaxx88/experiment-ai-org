"""Validate parsed public records before they enter the worker."""
import json
from pathlib import Path
import re

_DEFS = json.loads((Path(__file__).resolve().parents[2] / "contracts/v1/contracts.schema.json").read_text())["$defs"]


def _matches(rule, value):
    if "$ref" in rule:
        return _matches(_DEFS[rule["$ref"].split("/")[-1]], value)
    match rule["type"]:
        case "object":
            fields = rule["properties"]
            return (isinstance(value, dict) and value.keys() == fields.keys()
                    and all(_matches(field, value[key]) for key, field in fields.items()))
        case "array":
            return (isinstance(value, list) and rule["minItems"] <= len(value) <= rule["maxItems"]
                    and all(_matches(rule["items"], element) for element in value))
        case "string":
            if not isinstance(value, str):
                return False
            if "enum" in rule:
                return value in rule["enum"]
            if "pattern" in rule:
                return re.fullmatch(rule["pattern"], value) is not None
            return rule["minLength"] <= len(value) <= rule["maxLength"]
        case "integer":
            return (type(value) in (int, float) and rule["minimum"] <= value <= rule["maximum"]
                    and int(value) == value)
    return False


def validate(name: str, value: object) -> None:
    if name not in _DEFS or not _matches(_DEFS[name], value):
        raise ValueError("Invalid Nusa v1 contract")
