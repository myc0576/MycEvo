"""Side-effect-free discovery and validation of installed tools."""

from __future__ import annotations

from copy import deepcopy
from typing import Any

from jsonschema import Draft202012Validator

from .contracts import canonical, resources
from .methods import check_dimensions

J = dict[str, Any]


def list_tools(*, include_adapters: bool = False) -> list[J]:
    """Keep the offline Python enumeration safe for callers of builtins.evaluate."""
    return deepcopy([spec for spec in resources("tool").values()
                     if include_adapters or spec["implementation"] != "byo_adapter"])


def describe(tool_id: str) -> J:
    if not isinstance(tool_id, str):
        raise ValueError("invalid_input")
    return deepcopy(resources("tool")[tool_id])


def search(query: str, *, domain: str | None = None) -> list[J]:
    if not isinstance(query, str) or (domain is not None and not isinstance(domain, str)):
        raise ValueError("invalid_input")
    terms = query.casefold().split()
    matches = []
    for spec in list_tools(include_adapters=True):
        if domain is not None and domain != spec["domain"]:
            continue
        text = " ".join(spec[k] for k in ("tool_id", "title", "domain", "problem", "scope"))
        if all(term in text.casefold() for term in terms):
            matches.append(spec)
    return matches


def validate_inputs(tool_id: str, inputs: J) -> None:
    if type(tool_id) is not str or len(canonical(inputs)) > 65536:
        raise ValueError("invalid_input")
    tool = resources("tool")[tool_id]
    schema = tool["input_schema"]
    if not Draft202012Validator(schema).is_valid(inputs):
        raise ValueError("invalid_input")
    if tool["implementation"] == "byo_adapter":
        return  # Fixed dimensions in the closed input schemas.
    try:
        check_dimensions(tool_id, inputs)
    except (ArithmeticError, TypeError, ValueError, IndexError):
        raise ValueError("invalid_input") from None
