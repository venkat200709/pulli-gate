import hashlib
import json
import os
import socket
import subprocess
import sys
import time
from pathlib import Path

import checkov.main
from links import configured, flat, resources, without_index
from stages import WORK, Log, StageFailed, conftest, linked, prepare, read_checkov, receive, show, write_plan

SOCKET = "/tmp/watch.sock"
STATE = "/work/terraform.tfstate"
PROVIDERS = Path("/opt/terraform/providers")
IDLE = int(os.environ.get("PULLI_IDLE", "900"))
EMULATOR = json.loads(os.environ.get("PULLI_EMULATOR", "{}"))
READY_SECONDS = 60
MOST = 2000
RESTLESS = {"latest_restorable_time"}
FILLED_IN = {"aws_instance": "primary_network_interface", "aws_vpc_endpoint": "policy"}
BLOCKS = ("block_public_acls", "ignore_public_acls", "block_public_policy", "restrict_public_buckets")

PROVIDER = """
provider "aws" {{
  region                      = {region}
  s3_use_path_style           = true
  skip_credentials_validation = true
  skip_metadata_api_check     = true
  skip_region_validation      = true
  skip_requesting_account_id  = true
{own}
}}
"""


def provider(region):
    own = "\n".join(f"  {name} = {json.dumps(value)}" for name, value in EMULATOR["provider"].items())
    return PROVIDER.format(region=json.dumps(region), own=own)


def client(service, region):
    import boto3

    return boto3.client(service, region_name=region, endpoint_url=EMULATOR["endpoint"], **EMULATOR["client"])


def terraform(*args):
    return ["terraform", *args, f"-state={STATE}"]


def as_deployed(plan):
    root = plan["prior_state"]["values"]["root_module"]
    blocks = configured(plan["configuration"]["root_module"])
    written = {item["address"]: item.get("expressions", {}) for item in blocks}
    for item in resources(root):
        name = FILLED_IN.get(item["type"])
        if name and name not in written.get(without_index(item["address"]), {}):
            item["values"].pop(name, None)
    changes = [
        {
            **{key: item[key] for key in ("address", "mode", "type", "name", "provider_name")},
            "change": {"actions": ["no-op"], "before": item["values"], "after": item["values"], "after_unknown": {}},
        }
        for item in resources(root)
    ]
    return linked(flat({**plan, "planned_values": {"root_module": root}, "resource_changes": changes}))


def readable(value, hidden):
    if hidden is True:
        return "hidden"
    if value is None or isinstance(value, str):
        return value if value is None else value[:MOST]
    return json.dumps(value, indent=2, sort_keys=True)[:MOST]


def empty(value):
    return value in (None, "", [], {}, False, 0)


def settings(change):
    before, after = change["before"] or {}, change["after"] or {}
    hides = [change.get(name) or {} for name in ("before_sensitive", "after_sensitive")]
    found = []
    for name in sorted({*before, *after} - RESTLESS):
        old, new = before.get(name), after.get(name)
        if old == new or (empty(old) and empty(new) and type(old) is not type(new)):
            continue
        found.append(
            {"name": name, "before": readable(old, hides[0].get(name)), "after": readable(new, hides[1].get(name))}
        )
    return found


def without_copies(found):
    said = [
        (item["resource"].split(".")[0], setting["before"], setting["after"])
        for item in found
        for setting in item["settings"]
    ]
    for item in found:
        kind = item["resource"].split(".")[0]
        item["settings"] = [
            setting
            for setting in item["settings"]
            if setting["name"] != "policy"
            or not any(
                other.startswith(f"{kind}_") and (before, after) == (setting["before"], setting["after"])
                for other, before, after in said
            )
        ]
    return [item for item in found if item["settings"] or item["how"] == "deleted"]


def drift_in(plan):
    found = []
    for item in plan.get("resource_drift", []):
        change = item["change"]
        if "delete" in change["actions"]:
            found.append({"resource": item["address"], "how": "deleted", "settings": []})
        elif changed := settings(change):
            found.append({"resource": item["address"], "how": "changed", "settings": changed})
    return sorted(without_copies(found), key=lambda item: item["resource"])


def warm_checkov(log, path):
    started, out = time.monotonic(), Path("/tmp/checkov.json")
    child = os.fork()
    if not child:
        code = 1
        try:
            target = os.open(out, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
            os.dup2(target, 1)
            args = [
                "--file",
                str(path),
                "--framework",
                "terraform_plan",
                "--output",
                "json",
                "--skip-download",
                "--compact",
            ]
            code = checkov.main.Checkov(argv=args).run(banner="") or 0
            sys.stdout.flush()
        finally:
            os._exit(code)
    _, status = os.waitpid(child, 0)
    log.took("checkov_plan", started)
    if os.waitstatus_to_exitcode(status) not in (0, 1):
        raise StageFailed("checkov_plan", "Checkov stopped")
    return read_checkov("checkov_plan", out.read_text())


class Watch:
    def __init__(self):
        self.region = "us-east-1"
        self.last = None
        self.provider = None

    def warm(self):
        log = Path("/tmp/provider.log")
        name = next(path for path in PROVIDERS.rglob("terraform-provider-aws*") if path.is_file())
        with log.open("w") as out:
            self.provider = subprocess.Popen(
                [str(name), "-debug"], stdin=subprocess.DEVNULL, stdout=out, stderr=subprocess.STDOUT
            )
        until = time.monotonic() + READY_SECONDS
        while "TF_REATTACH_PROVIDERS=" not in (text := log.read_text()):
            if time.monotonic() > until or self.provider.poll() is not None:
                raise StageFailed("provider", "The AWS provider did not start")
            time.sleep(0.05)
        os.environ["TF_REATTACH_PROVIDERS"] = text.split("TF_REATTACH_PROVIDERS=", 1)[1].splitlines()[0].strip("' ")

    def ready(self):
        if self.provider is None or self.provider.poll() is not None:
            self.warm()

    def apply(self, log, extra=()):
        errors = {}
        args = terraform("apply", "-auto-approve", "-json", *extra)
        process = subprocess.Popen(args, cwd=WORK, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        started = time.monotonic()
        for line in process.stdout:
            if not line.startswith("{"):
                continue
            item = json.loads(line)
            if item["type"] == "change_summary" and item["changes"]["operation"] == "plan":
                log.say({"parts": item["changes"]["add"] + item["changes"]["change"]})
            elif item["type"] == "apply_complete" and item["hook"].get("action") != "read":
                hook = item["hook"]
                log.say({"part": hook["resource"]["addr"], "seconds": hook.get("elapsed_seconds", 0)})
            elif item["type"] == "diagnostic" and item["diagnostic"]["severity"] == "error":
                found = item["diagnostic"]
                errors.setdefault(
                    found.get("address") or "", f"{found['summary']} {found.get('detail', '')}".strip()[:600]
                )
        process.wait()
        log.took("apply", started)
        return errors, process.returncode

    def deploy(self, log, given):
        self.ready()
        if not WORK.exists():
            receive(given)
            self.region = given["region"]
            prepare(provider(self.region))
            (WORK / "pulli_emulator_override.tf").write_text(given["adjusted"])
            log.run("init", ["terraform", "init", "-backend=false", "-json"])
        errors, code = self.apply(log)
        if code and not Path(STATE).exists():
            raise StageFailed("apply", next(iter(errors.values()), "Terraform could not deploy this"))
        self.settle(log)
        self.last = None
        return {"errors": [{"resource": name, "why": why} for name, why in errors.items()], **self.inspect(log)}

    def settle(self, log):
        log.run("settle", terraform("apply", "-refresh-only", "-auto-approve", "-no-color"))

    def refresh(self, log):
        args = terraform("plan", "-refresh-only", "-detailed-exitcode", "-no-color", "-out=pulli.tfplan")
        return log.run("refresh", args, ok=(0, 2)).returncode == 2

    def inspect(self, log):
        self.refresh(log)
        return self.judged(log, as_deployed(show(log, "pulli.tfplan")))

    def judged(self, log, plan):
        path = write_plan(plan)
        return {"plan": plan, "findings": {"plan": warm_checkov(log, path), "opa": conftest(log, path), "source": []}}

    def look(self, log, given):
        self.ready()
        if not self.refresh(log):
            return self.unchanged()
        plan = show(log, "pulli.tfplan")
        drift = drift_in(plan)
        if not drift:
            return self.unchanged()
        digest = hashlib.sha256(json.dumps(drift, sort_keys=True).encode()).hexdigest()
        if digest == self.last:
            return {"changed": True, "news": False}
        self.last = digest
        return {"changed": True, "news": True, "drift": drift, **self.judged(log, as_deployed(plan))}

    def unchanged(self):
        before, self.last = self.last, None
        return {"changed": False, "news": before is not None}

    def bucket(self, address):
        for item in json.loads(Path(STATE).read_text())["resources"]:
            for instance in item["instances"]:
                key = instance.get("index_key")
                index = "" if key is None else f"[{json.dumps(key)}]"
                if item["type"] == "aws_s3_bucket" and f"aws_s3_bucket.{item['name']}{index}" == address:
                    return instance["attributes"]["bucket"]
        raise StageFailed("make_public", f"{address} is not on the emulator")

    def make_public(self, log, given):
        name, s3 = self.bucket(given["resource"]), client("s3", self.region)
        s3.put_public_access_block(
            Bucket=name,
            PublicAccessBlockConfiguration={
                "".join(part.capitalize() for part in setting.split("_")): False for setting in BLOCKS
            },
        )
        try:
            policy = json.loads(s3.get_bucket_policy(Bucket=name)["Policy"])
        except s3.exceptions.ClientError:
            policy = {"Version": "2012-10-17", "Statement": []}
        everyone = {
            "Sid": "MadePublicOnPurpose",
            "Effect": "Allow",
            "Principal": "*",
            "Action": "s3:GetObject",
            "Resource": f"arn:aws:s3:::{name}/*",
        }
        policy["Statement"] = [item for item in policy["Statement"] if item.get("Sid") != everyone["Sid"]] + [everyone]
        s3.put_bucket_policy(Bucket=name, Policy=json.dumps(policy))
        return {}


def wait_for_emulator():
    until = time.monotonic() + READY_SECONDS
    while True:
        try:
            client("sts", "us-east-1").get_caller_identity()
            return
        except Exception as error:
            if time.monotonic() > until:
                raise SystemExit(f"the emulator did not start: {error}") from error
            time.sleep(0.25)


def answer(watch, connection):
    with connection, connection.makefile("rw") as talk:

        def say(line):
            talk.write(json.dumps(line) + "\n")
            talk.flush()

        given = json.loads(talk.readline())
        log = Log(say)
        try:
            work = {"deploy": watch.deploy, "look": watch.look, "make_public": watch.make_public}[given["command"]]
            result = {"ok": True, **work(log, given)}
        except StageFailed as failure:
            result = {"ok": False, "failed_stage": failure.stage, "error": failure.detail, "problems": failure.problems}
        except Exception as error:
            result = {
                "ok": False,
                "failed_stage": given.get("command"),
                "error": f"{type(error).__name__}: {error}"[:600],
                "problems": [],
            }
        say({"result": {**result, "seconds": log.seconds}})


def serve():
    os.environ |= EMULATOR["environment"]
    wait_for_emulator()
    os.environ["AWS_ENDPOINT_URL"] = EMULATOR["endpoint"]
    watch = Watch()
    watch.warm()
    with socket.socket(socket.AF_UNIX) as server:
        server.bind(SOCKET)
        server.listen()
        server.settimeout(IDLE)
        while True:
            try:
                connection, _ = server.accept()
            except TimeoutError:
                return
            connection.settimeout(None)
            try:
                answer(watch, connection)
            except (OSError, ValueError):
                continue


if __name__ == "__main__":
    serve()
