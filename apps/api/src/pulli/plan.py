import re
from collections.abc import Iterator
from typing import Any

CALLS = re.compile(r"^(?:module\.[\w-]+(?:\[(?:\"[^\"]*\"|[^\]]*)\])?\.)+")
Plan = dict[str, Any]
Resource = dict[str, Any]


def _walk(module: dict[str, Any]) -> Iterator[Resource]:
    yield from module.get("resources", [])
    for child in module.get("child_modules", []):
        yield from _walk(child)


def in_its_module(address: str) -> str:
    return CALLS.sub("", address)


def kind_of(address: str) -> str:
    return in_its_module(address).split(".")[0]


def without_index(address: str) -> str:
    return re.sub(r"\[(?:\"[^\"]*\"|[^\]]*)\]", "", address)


def managed(plan: Plan) -> list[Resource]:
    return [item for item in _walk(plan["planned_values"]["root_module"]) if item["mode"] == "managed"]


def values_of(plan: Plan, address: str) -> dict[str, Any]:
    return next((item["values"] for item in managed(plan) if item["address"] == address), {})


def linked(plan: Plan, address: str, path: str) -> list[str]:
    return plan["links"].get(address, {}).get(path, [])


def attached(plan: Plan, place: str, target: str) -> list[Resource]:
    kind, path = place.split(".", 1)
    return [item for item in managed(plan) if item["type"] == kind and target in linked(plan, item["address"], path)]


def first(value: Any) -> dict[str, Any]:
    if isinstance(value, list) and value and isinstance(value[0], dict):
        return value[0]
    return {}
