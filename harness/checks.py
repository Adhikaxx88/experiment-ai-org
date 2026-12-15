"""Small declarative check engine. It never executes code from a workflow."""
from copy import deepcopy

def path(obj, keys):
    for key in keys:
        if isinstance(obj, list):
            if type(key) is not int or key < 0:
                raise KeyError(key)
        obj = obj[key]
    return obj

def check_all(checks, output):
    results = []
    for c in checks:
        try:
            actual = path(output, c["path"])
            expected = c["value"]
            op = c.get("op", "eq")
            if op == "eq":
                ok = type(actual) is type(expected) and actual == expected
            elif op == "nonempty":
                ok = bool(actual)
            elif op == "contains":
                ok = expected in actual
            else:
                raise ValueError(f"unknown check operator {op}")
        except (KeyError, IndexError, TypeError):
            ok = False
        results.append({"id": c["id"], "passed": ok, "rule": c.get("rule")})
    return results

def public_metadata(checks):
    return [{"id": c["id"], "description": c["description"]} for c in checks]

def validate_output(schema, output, checks):
    from jsonschema import Draft202012Validator
    schema_errors = sorted(e.json_path for e in Draft202012Validator(schema).iter_errors(output))
    results = [{"id": "output_schema", "passed": not schema_errors, "paths": schema_errors}]
    return results + check_all(checks, output)

def public_inputs(spec, records, accepted):
    return {
        "records": {key: deepcopy(records[key]) for key in spec["records"]},
        "dependencies": {key: deepcopy(accepted[key]) for key in spec["depends_on"]},
    }
