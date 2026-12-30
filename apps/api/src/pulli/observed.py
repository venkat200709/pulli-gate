from collections.abc import Iterator, Sequence
from typing import Any, get_args

from pulli import rights
from pulli.intent import (
    DATABASE_PORTS,
    FOLDER_PORT,
    Baseline,
    Duty,
    Engine,
    ExpiresAfter,
    GrantsRights,
    Job,
    KeepsVersions,
    OwnKey,
    ReachedByServers,
    ReachedFromNetwork,
    ReceivesAccessLogs,
    RecordsCalls,
    RunsEngine,
    ServesWeb,
    StaysInside,
    StoresFiles,
)
from pulli.jobs import does, expiry_days
from pulli.plan import Plan, Resource, managed


def _reached(plan: Plan, port: int) -> Iterator[Job]:
    servers = [item["address"].split(".", 1)[1] for item in managed(plan) if item["type"] == "aws_instance"]
    yield from (ReachedByServers(port=port, servers=(name,)) for name in servers)
    yield ReachedFromNetwork(port=port)


def _candidates(plan: Plan, item: Resource) -> Iterator[Job]:
    match item["type"]:
        case "aws_s3_bucket":
            yield from (KeepsVersions(), OwnKey(), ReceivesAccessLogs())
            yield from (ExpiresAfter(days=days) for days in expiry_days(plan, item["address"]))
        case "aws_db_instance":
            engine = item["values"].get("engine")
            if engine in get_args(Engine):
                yield RunsEngine(engine=engine)
            if port := item["values"].get("port") or DATABASE_PORTS.get(engine):
                yield from _reached(plan, int(port))
        case "aws_efs_file_system":
            yield from _reached(plan, FOLDER_PORT)
        case "aws_instance":
            yield from (ServesWeb(), StaysInside())
            buckets = [found["address"] for found in managed(plan) if found["type"] == "aws_s3_bucket"]
            yield from (StoresFiles(buckets=(name.split(".", 1)[1],)) for name in buckets)
        case "aws_cloudtrail":
            yield RecordsCalls()
        case "aws_iam_role" | "aws_iam_group":
            yield GrantsRights()
        case _:
            return


def observe(plan: Plan, findings: Sequence[dict[str, Any]] = ()) -> Baseline:
    items = managed(plan)
    strangers = [who for _, who in rights.strangers(plan, ())]
    return Baseline(
        resources=tuple(item["address"] for item in items),
        duties=tuple(
            Duty(address=item["address"], job=job)
            for item in items
            for job in _candidates(plan, item)
            if does(job, plan, item["address"], findings)
        ),
        accounts=tuple(dict.fromkeys(who.split()[-1] for who in strangers if who.startswith("AWS account "))),
    )
