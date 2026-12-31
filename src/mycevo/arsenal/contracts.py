"""Validation of packaged contracts and finite UTF-8 JSON payloads."""

from __future__ import annotations

import json
import math
from functools import lru_cache
from importlib.resources import files
from typing import Any

from jsonschema import Draft202012Validator
from jsonschema.exceptions import SchemaError, ValidationError
from packaging.specifiers import SpecifierSet
from referencing import Registry
from referencing.exceptions import Unresolvable
from referencing.jsonschema import DRAFT202012

J = dict[str, Any]


def _check_json(value: Any, depth: int = 0) -> None:
    if depth > 64:
        raise ValueError("invalid_input")
    if type(value) is dict:
        for key, child in value.items():
            if type(key) is not str:
                raise ValueError("invalid_input")
            _check_json(child, depth + 1)
    elif type(value) is list:
        for child in value:
            _check_json(child, depth + 1)
    elif type(value) in (int, float):
        if not math.isfinite(value):
            raise ValueError("invalid_input")
    elif value is not None and type(value) not in (bool, str):
        raise ValueError("invalid_input")


def canonical(value: Any) -> bytes:
    try:
        _check_json(value)
        return json.dumps(value, sort_keys=True, ensure_ascii=False, allow_nan=False,
                          separators=(",", ":")).encode("utf-8")
    except (TypeError, ValueError, OverflowError, RecursionError):
        raise ValueError("invalid_input") from None


@lru_cache(maxsize=3)
def _validator(kind: str) -> Draft202012Validator:
    if kind not in ("tool", "receipt", "environment"):
        raise ValueError("invalid_input")
    path = files("mycevo").joinpath("schemas", f"arsenal-{kind}.v1.schema.json")
    return Draft202012Validator(json.loads(path.read_text(encoding="utf-8")))


def _local_only(node: Any, resolver: Any) -> None:
    if isinstance(node, list):
        for item in node:
            _local_only(item, resolver)
    if isinstance(node, dict):
        for key, item in node.items():
            if key in ("$ref", "$dynamicRef", "$recursiveRef"):
                if not isinstance(item, str) or not item.startswith("#"):
                    raise ValueError("invalid_input")
                resolver.lookup(item)
            if key == "$schema" and item != Draft202012Validator.META_SCHEMA["$id"]:
                raise ValueError("invalid_input")
            _local_only(item, resolver)


def validate(kind: str, value: J) -> None:
    canonical(value)
    try:
        _validator(kind).validate(value)
        if kind == "tool":
            for field in ("tool_id", "domain", "environment_id", "title"):
                limit = 512 if field == "title" else 128
                if len(value[field].encode("utf-8")) > limit:
                    raise ValueError("invalid_input")
            for key in ("input_schema", "output_schema"):
                Draft202012Validator.check_schema(value[key])
                resource = DRAFT202012.create_resource(value[key])
                _local_only(value[key], Registry().resolver_with_root(resource))
            validator = Draft202012Validator(value["input_schema"])
            for control in value["controls"].values():
                validator.validate(control["inputs"])
        elif kind == "environment":
            if len(value["environment_id"].encode("utf-8")) > 128:
                raise ValueError("invalid_input")
            SpecifierSet(value["version_spec"])
    except (TypeError, ValueError, SchemaError, ValidationError, RecursionError, Unresolvable):
        raise ValueError("invalid_input") from None


@lru_cache(maxsize=2)
def resources(kind: str) -> dict[str, J]:
    """Read only installed resources. Public callers receive separate copies."""
    root = files("mycevo.arsenal").joinpath("specs", kind + "s")
    records = {}
    paths = list(root.iterdir())
    if kind == "tool":
        paths.extend(files("mycevo.arsenal.adapters").joinpath("specs").iterdir())
    for path in sorted(paths, key=lambda entry: entry.name):
        if path.name.endswith(".json"):
            record = json.loads(path.read_text(encoding="utf-8"))
            validate(kind, record)
            key = record[kind + "_id"]
            if kind == "tool" and record["implementation"] == "byo_adapter":
                from .adapters.runner import TOOLS

                if (TOOLS.get(record["environment_id"]) != key or
                        set(record["side_effects"]) != {"read_workspace", "write_workspace", "spawn_process"}):
                    raise ValueError("invalid_input")
            if path.name != key + ".json" or key in records:
                raise ValueError("invalid_input")
            records[key] = record
    return dict(sorted(records.items()))
