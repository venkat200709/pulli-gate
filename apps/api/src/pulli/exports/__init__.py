import json
from typing import Any

from pulli.actions import Result
from pulli.exports.sarif import sarif
from pulli.library import Library


def told_as_data(result: Result) -> dict[str, Any]:
    found = result.verdict
    assert found is not None
    told = result.model_dump(mode="json", exclude={"bundle", "question", "code"})
    told["verdict"] |= {"passes": found.passes, "closed": found.closed, "headline": found.headline}
    return told


def exported(kind: str, library: Library, result: Result) -> bytes:
    assert result.verdict is not None
    if kind == "json":
        return json.dumps(told_as_data(result), indent=2, ensure_ascii=False).encode() + b"\n"
    if kind == "sarif":
        return sarif(library, result.verdict.benchmark, [("", result.verdict, result.code)])
    assert result.bundle is not None
    if kind == "zip":
        return result.bundle
    from pulli.exports.pdf import pdf

    return pdf(library, result.verdict, result.bundle, result.code, result.rounds)
