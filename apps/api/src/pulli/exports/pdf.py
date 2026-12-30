import io
import json
import zipfile
from importlib.resources import as_file, files
from typing import Any

import typst

from pulli.library import Library
from pulli.verdict import Verdict

NAMES = {"terraform": "Terraform", "aws provider": "the AWS provider", "checkov": "Checkov", "conftest": "Conftest"}


def _tools(told: dict[str, str]) -> str:
    said = [f"{name} {told[key]}" for key, name in NAMES.items() if key in told]
    return " and ".join([", ".join(said[:-1]), said[-1]]) if len(said) > 1 else "".join(said) or "no tool"


def _unreviewed(library: Library, found: Verdict) -> int:
    return len([item for item in found.checks if library.controls[item.control].reviewed_by is None])


def _seal(bundle: bytes) -> str:
    with zipfile.ZipFile(io.BytesIO(bundle)) as archive:
        drawn = next((name for name in archive.namelist() if name.endswith("/seal.svg")), None)
        return archive.read(drawn).decode() if drawn else ""


def pdf(library: Library, found: Verdict, bundle: bytes, code: dict[str, str], rounds: tuple[str, ...]) -> bytes:
    with zipfile.ZipFile(io.BytesIO(bundle)) as archive:
        report: dict[str, Any] = json.loads(archive.read(f"{found.run}/report.json"))
    drawn = _seal(bundle)
    data = {
        "report": report,
        "verdict": {**found.model_dump(mode="json"), "passes": found.passes, "headline": found.headline},
        "files": code,
        "rounds": rounds,
        "date": report["started"][:10],
        "tools": _tools(found.tools),
        "seal": bool(drawn),
        "unreviewed": _unreviewed(library, found),
    }
    with as_file(files("pulli.exports")) as home:
        return typst.compile(
            str(home / "report.typ"),
            root=str(home),
            font_paths=[str(home / "fonts")],
            ignore_system_fonts=True,
            sys_inputs={"data": json.dumps(data), "seal": drawn},
            pdf_standards="ua-1",
        )
