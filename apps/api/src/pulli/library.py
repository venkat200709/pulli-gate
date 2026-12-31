import hashlib
import json
from functools import cached_property
from pathlib import Path
from typing import TYPE_CHECKING, Any, Literal

import yaml
from pydantic import Field

from pulli import hcl
from pulli.shapes import Frozen

if TYPE_CHECKING:
    from pulli.examples import Examples
    from pulli.patterns import Patterns
    from pulli.provider import Provider


class Benchmark(Frozen):
    title: str
    default: bool
    link: str


class Check(Frozen):
    tool: Literal["checkov", "opa"]
    id: str
    through: str | None = None
    written_in: str | None = None
    line: str | None = None


class Entry(Frozen):
    slug: str
    title: str
    numbers: dict[str, str] = Field(min_length=1)
    applies_to: tuple[str, ...]


class Control(Entry):
    summary: str
    when_open: str
    seen_in: dict[str, tuple[str, ...]] = Field(default_factory=dict)
    replaces: tuple[str, ...] = ()
    snippet: str = "pass"
    snippet_for_access_logs: str | None = None
    snippet_beside: str | None = None
    checks: tuple[Check, ...] = Field(min_length=1)
    proposed_by: str
    reviewed_by: Literal["Venkatesan", "Neethivendhan"] | None


class Unchecked(Entry):
    why: str


class Library:
    def __init__(self, home: Path) -> None:
        self.home = home
        mapping = yaml.safe_load((home / "mapping.yaml").read_text())
        self.benchmarks = {name: Benchmark(**item) for name, item in mapping["benchmarks"].items()}
        self.controls = {item["slug"]: Control(**item) for item in mapping["controls"]}
        self.not_visible = tuple(Unchecked(**item) for item in mapping["not_visible"])
        self.not_covered = tuple(Unchecked(**item) for item in mapping["not_covered"])

    @cached_property
    def patterns(self) -> "Patterns":
        from pulli.patterns import Patterns

        return Patterns(self.home / "patterns")

    @cached_property
    def provider(self) -> "Provider":
        from pulli.provider import Provider

        return Provider(self.home / "provider.json.gz")

    @cached_property
    def examples(self) -> "Examples":
        from pulli.examples import Examples

        return Examples(self.home, self.provider)

    @cached_property
    def default_benchmark(self) -> str:
        return next(name for name, item in self.benchmarks.items() if item.default)

    @cached_property
    def example(self) -> str:
        return (self.home / "example.tf").read_text()

    @cached_property
    def policies(self) -> dict[str, str]:
        return {path.name: path.read_text() for path in sorted((self.home / "policy").glob("*.rego"))}

    @cached_property
    def version(self) -> str:
        parts = [(self.home / "mapping.yaml").read_text(), *self.policies.values()]
        parts += [self.snippet(slug, "logs") for slug in sorted(self.controls)]
        parts += [path.read_text() for path in sorted((self.home / "patterns").glob("*/*.tf"))]
        parts += [path.read_text() for path in sorted((self.home / "extras").rglob("*.tf"))]
        return hashlib.sha256("\n".join(parts).encode()).hexdigest()[:12]

    @cached_property
    def rules(self) -> str:
        checks = {
            item.slug: [item.numbers, item.applies_to, item.replaces, [check.model_dump() for check in item.checks]]
            for item in self.controls.values()
        }
        parts = [json.dumps(checks, sort_keys=True), *self.policies.values()]
        return hashlib.sha256("\n".join(parts).encode()).hexdigest()[:12]

    @cached_property
    def published(self) -> dict[str, Any]:
        return yaml.safe_load((self.home / "published.yaml").read_text())

    def for_type(self, kind: str, benchmark: str) -> list[Control]:
        return [item for item in self.controls.values() if kind in item.applies_to and benchmark in item.numbers]

    def answered(self, benchmark: str) -> set[str]:
        controls = [item for item in self.controls.values() if benchmark in item.numbers]
        return {name for item in controls for name in (*item.replaces, *(check.id for check in item.checks))}

    def settings_beside(self, slug: str, kind: str) -> dict[str, str]:
        if (fixture := self.controls[slug].snippet_beside) is None:
            return {}
        blocks = hcl.blocks((self.home / "fixtures" / slug / fixture / "main.tf").read_text())
        text = next((block.text for block in blocks if block.labels[0] == kind), "")
        return {name: text[start:end].strip() for name, (start, end) in hcl.settings(text).items()}

    def snippet(self, slug: str, name: str, access_logs: bool = False) -> str:
        control = self.controls[slug]
        kinds = control.applies_to
        fixture = (access_logs and control.snippet_for_access_logs) or control.snippet
        blocks = hcl.blocks((self.home / "fixtures" / slug / fixture / "main.tf").read_text())
        example = next(block.labels[1] for block in blocks if block.labels[0] in kinds)
        shown = [block for block in blocks if block.address != f"aws_s3_bucket.{example}"]
        if fixture != control.snippet:
            homes = {(check.written_in or "").split(".")[0] for check in control.checks}
            shown = [block for block in shown if block.labels[0] in homes]
        text = "\n\n".join(block.text for block in shown)
        for block in blocks:
            kind, label = block.labels
            if label == example or label.startswith(f"{example}_"):
                text = hcl.renamed(text, kind, label, name + label.removeprefix(example))
        return text
