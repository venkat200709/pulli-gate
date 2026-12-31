import json
import os
import re
import shutil
import signal
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from importlib.metadata import version
from pathlib import Path

from links import fill, flat, links, resources, stand_ins
from lookups import serve

MOUNTED = Path("/in")
DEEP = "" if MOUNTED.exists() else "a/b/c/d/e/f/g/h"
HOME = MOUNTED if MOUNTED.exists() else Path("/work/in")
SOURCE = HOME / DEEP
POLICY = Path("/policy") if MOUNTED.exists() else Path("/work/policy")
WORK_HOME = Path("/work/stack")
WORK = WORK_HOME / DEEP
NAME = re.compile(r"(?:(?:\.\./){0,8}(?:[\w-][\w.-]*/)*)?[\w-][\w.-]*\.(?:tf|tfvars|rego)")

OFFLINE = """
provider "aws" {
  access_key                  = "offline"
  secret_key                  = "offline"
  skip_credentials_validation = true
  skip_metadata_api_check     = true
  skip_region_validation      = true
  skip_requesting_account_id  = true
}
"""

TOO_LARGE = {
    "summary": "The code needs more memory than the tools may use",
    "detail": "Look for a very large count, for_each or generated text.",
    "file": None,
    "line": None,
    "block": None,
}


class StageFailed(Exception):
    def __init__(self, stage, detail, problems=()):
        super().__init__(detail)
        self.stage = stage
        self.detail = detail
        self.problems = list(problems)


def on_error_output(line):
    print(json.dumps(line), file=sys.stderr, flush=True)


class Log:
    def __init__(self, say=on_error_output):
        self.seconds = {}
        self.say = say

    def took(self, stage, started):
        self.seconds[stage] = round(time.monotonic() - started, 2)
        self.say({"step": stage, "seconds": self.seconds[stage]})

    def run(self, stage, args, ok=(0,)):
        started = time.monotonic()
        done = subprocess.run(args, cwd=WORK if WORK.exists() else WORK_HOME.parent, capture_output=True, text=True)
        self.took(stage, started)
        if done.returncode == -signal.SIGKILL:
            raise StageFailed("limits", f"{stage} was stopped", [TOO_LARGE])
        if done.returncode not in ok:
            raise StageFailed(stage, (done.stderr or done.stdout)[-6000:], problems(done.stdout))
        return done


def problems(output):
    reports = []
    for line in output.splitlines() if output.startswith('{"') else [output]:
        try:
            reports.append(json.loads(line))
        except ValueError:
            continue
    for report in reports:
        for item in [report["diagnostic"]] if "diagnostic" in report else report.get("diagnostics", []):
            if item["severity"] != "error":
                continue
            place = item.get("range") or {}
            yield {
                "summary": item["summary"][:300],
                "detail": (item.get("detail") or item["summary"][300:])[:1500],
                "file": place.get("filename"),
                "line": place.get("start", {}).get("line"),
                "block": (item.get("snippet") or {}).get("context"),
            }


def receive(given=None):
    given = given or json.load(sys.stdin)
    for home, files in ((SOURCE, given["files"]), (POLICY, given.get("policies", {}))):
        home.mkdir(parents=True)
        for name, text in files.items():
            if not NAME.fullmatch(name):
                raise StageFailed("receive", f"{name[:80]} is not an allowed file name")
            (home / name).parent.mkdir(parents=True, exist_ok=True)
            (home / name).write_text(text)
    return given


def prepare(provider):
    shutil.copytree(HOME, WORK_HOME)
    source = "\n".join(path.read_text() for path in WORK.glob("*.tf"))
    declared = re.search(r'^\s*provider\s+"aws"', source, re.MULTILINE)
    name = "pulli_provider_override.tf" if declared else "pulli_provider.tf"
    (WORK / name).write_text(provider)


def region_of(plan):
    given = plan["configuration"].get("provider_config", {}).get("aws", {}).get("expressions", {}).get("region", {})
    return given.get("constant_value", os.environ["AWS_REGION"])


def override(address, values):
    lines = "\n".join(f"    {key} = {json.dumps(value)}" for key, value in values.items())
    return f"override_resource {{\n  target = {address}\n  values = {{\n{lines}\n  }}\n}}\n"


def resolve(plan, log):
    test = WORK / "pulli_resolve.tftest.hcl"
    plan.setdefault("resource_changes", [])
    given = stand_ins(plan, region_of(plan))
    test.write_text("\n".join(override(*item) for item in given.items()) + '\nrun "resolve" {\n  command = apply\n}\n')
    done = log.run("resolve", ["terraform", "test", "-json", "-verbose", f"-filter={test.name}"])
    test.unlink()
    states = [json.loads(line) for line in done.stdout.splitlines()]
    state = next(item["test_state"] for item in states if item["type"] == "test_state")
    known = {item["address"]: item["values"] for item in resources(state.get("root_module", {}))}
    return linked(flat(fill(plan, known, given)))


def linked(plan):
    return {**plan, "links": links(plan)}


def checkov(log, stage, args):
    done = log.run(
        stage,
        ["checkov", *args, "--output", "json", "--skip-download", "--compact"],
        ok=(0, 1),
    )
    return read_checkov(stage, done.stdout)


def near(path):
    return os.path.relpath(HOME / path.lstrip("/"), SOURCE)


def read_checkov(stage, text):
    report = json.loads(text)
    report = report[0] if isinstance(report, list) else report
    if "results" not in report:
        return []
    if report["results"]["parsing_errors"]:
        raise StageFailed(stage, f"Checkov could not read {report['results']['parsing_errors']}")
    return [
        {
            "tool": "checkov",
            "check": item["check_id"],
            "name": item["check_name"],
            "resource": item["resource"],
            "result": result,
            "file": near(item["file_path"]) if stage == "checkov_source" else item["file_path"].lstrip("/"),
            "lines": item["file_line_range"],
        }
        for result, key in (("pass", "passed_checks"), ("fail", "failed_checks"), ("skip", "skipped_checks"))
        for item in report["results"][key]
    ]


def conftest(log, plan_path):
    if not any(POLICY.glob("*.rego")):
        return []
    done = log.run(
        "opa",
        ["conftest", "test", str(plan_path), "--policy", str(POLICY), "--all-namespaces", "--output", "json"],
        ok=(0, 1),
    )
    findings = []
    for group in json.loads(done.stdout):
        for item in group.get("failures") or []:
            findings.append({"tool": "opa", "result": "fail", **item["metadata"]["details"], "message": item["msg"]})
        for item in group.get("warnings") or []:
            findings.append({"tool": "opa", "result": "pass", **item["metadata"]["details"], "message": item["msg"]})
    return findings


def write_plan(plan):
    path = WORK / "pulli_plan.json"
    path.write_text(json.dumps(plan if "links" in plan else linked(plan)))
    return path


def scan(log, plan):
    path = write_plan(plan)
    with ThreadPoolExecutor(3) as pool:
        on_plan = pool.submit(checkov, log, "checkov_plan", ["--file", str(path), "--framework", "terraform_plan"])
        on_source = pool.submit(
            checkov, log, "checkov_source", ["--directory", str(HOME), "--framework", "terraform"]
        )
        policies = pool.submit(conftest, log, path)
        return {"plan": on_plan.result(), "source": on_source.result(), "opa": policies.result()}


def show(log, name):
    return json.loads(log.run("show", ["terraform", "show", "-json", name]).stdout)


def init(log):
    log.run("init", ["terraform", "init", "-backend=false", "-json"])


def planned(log):
    os.environ["AWS_ENDPOINT_URL"] = serve()
    prepare(OFFLINE)
    init(log)
    with ThreadPoolExecutor(2) as pool:
        valid = pool.submit(log.run, "validate", ["terraform", "validate", "-json"])
        plan = pool.submit(log.run, "plan", ["terraform", "plan", "-refresh=false", "-json", "-out=pulli.tfplan"])
        valid.result()
        plan.result()
    return resolve(show(log, "pulli.tfplan"), log)


def check(log):
    formatted = log.run("fmt", ["terraform", "fmt", "-check", "-recursive", str(SOURCE)], ok=(0, 3)).returncode == 0
    plan = planned(log)
    return {"formatted": formatted, "plan": plan, "findings": scan(log, plan)}


def validate(log):
    names = receive()["files"]
    log.run("fmt", ["terraform", "fmt", "-recursive", str(HOME)], ok=(0, 2))
    plan = planned(log)
    return {"files": {name: (SOURCE / name).read_text() for name in sorted(names)}, "plan": plan}


def judge(log):
    given = receive()
    WORK.mkdir(parents=True)
    return {"findings": scan(log, given["plan"]), "tools": tools()}


def tools():
    pins = json.loads((Path(__file__).parent / "versions.json").read_text())
    return {
        "terraform": pins["terraform"]["version"],
        "aws provider": pins["providers"]["hashicorp/aws"]["version"],
        "checkov": version("checkov"),
        "conftest": pins["conftest"]["version"],
    }


def name_tools(log):
    return {"tools": tools()}


STAGES = {"check": check, "validate": validate, "judge": judge, "tools": name_tools}


def main(mode):
    signal.alarm(int(os.environ.get("PULLI_SECONDS", "300")))
    os.environ.setdefault("AWS_REGION", "us-east-1")
    log = Log()
    started = time.monotonic()
    try:
        result = {"ok": True, **STAGES[mode](log)}
    except StageFailed as failure:
        result = {"ok": False, "failed_stage": failure.stage, "error": failure.detail, "problems": failure.problems}
    result["seconds"] = {**log.seconds, "total": round(time.monotonic() - started, 2)}
    json.dump(result, sys.stdout)


if __name__ == "__main__":
    main(sys.argv[1])
