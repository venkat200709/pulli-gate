from collections.abc import Iterable

from pulli.dots import Advice, Dot, DotResult, Finding, advice, judge, newcomers
from pulli.intent import Baseline, IntentSpec
from pulli.jobs import buckets_from_outside, keys_from_outside, losses
from pulli.library import Library
from pulli.modules import apart, scoped
from pulli.plan import Plan
from pulli.repair_rule import Judged, judged, key
from pulli.sandbox import OnStep, Sandbox, ToolFault
from pulli.screen import start_up_script
from pulli.shapes import Frozen


class Checked(Frozen):
    judged: Judged
    newcomers: tuple[Dot, ...]
    newcomer_results: tuple[DotResult, ...]
    advice: tuple[Advice, ...]
    findings: list[Finding]
    tools: dict[str, str]
    keys_from_outside: tuple[str, ...]
    buckets_from_outside: tuple[str, ...]
    scripts_unread: tuple[str, ...]


def merged(on_plan: Iterable[Finding], on_source: Iterable[Finding]) -> list[Finding]:
    planned = list(on_plan)
    known = {key(item) for item in planned}
    return planned + [item for item in on_source if key(item) not in known]


def assess(
    library: Library,
    benchmark: str,
    intent: IntentSpec,
    dots: tuple[Dot, ...],
    code: str,
    plan: Plan,
    result: dict[str, list[Finding]],
    tools: dict[str, str],
    baseline: Baseline | None = None,
) -> Checked:
    findings = merged(result["plan"] + result["opa"], result["source"])
    evidence = result["plan"] + result["opa"]
    joining = newcomers(library, benchmark, plan, dots)
    return Checked(
        judged=judged(
            judge(library, dots, plan, evidence, code), findings, plan, losses(intent, plan, evidence, baseline)
        ),
        newcomers=joining,
        newcomer_results=judge(library, joining, plan, evidence, code),
        advice=advice(library, benchmark, findings, code),
        findings=findings,
        tools=tools,
        keys_from_outside=keys_from_outside(plan),
        buckets_from_outside=buckets_from_outside(plan),
        scripts_unread=tuple(block.address for block in scoped(code) if start_up_script(block)),
    )


async def check(
    sandbox: Sandbox,
    library: Library,
    benchmark: str,
    intent: IntentSpec,
    dots: tuple[Dot, ...],
    code: str,
    plan: Plan,
    on_step: OnStep,
    baseline: Baseline | None = None,
) -> Checked:
    given = {"files": apart(code), "policies": library.policies, "plan": plan}
    result = await sandbox.run("judge", given, on_step)
    if not result["ok"]:
        raise ToolFault(f"Pulli could not run its checks, at {result['failed_stage']}: {result['error'][-300:]}")
    return assess(library, benchmark, intent, dots, code, plan, result["findings"], result["tools"], baseline)
