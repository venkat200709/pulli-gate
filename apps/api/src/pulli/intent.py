from enum import StrEnum
from typing import Annotated, Literal, Self

from pydantic import Field, model_validator

from pulli.shapes import Frozen

DATABASE_PORTS = {"postgres": 5432, "mysql": 3306, "mariadb": 3306}
FOLDER_PORT = 2049

Name = Annotated[str, Field(pattern=r"^[a-z][a-z0-9_]{0,39}$")]
Region = Annotated[str, Field(pattern=r"^[a-z]{2}(-[a-z]+)+-\d$")]
Account = Annotated[str, Field(pattern=r"^\d{12}$")]
Days = Annotated[int, Field(ge=1, le=36500)]
Engine = Literal["postgres", "mysql", "mariadb"]
Alias = Annotated[str, Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9/_-]{0,199}$")]


class Sensitivity(StrEnum):
    INTERNAL = "internal"
    CONFIDENTIAL = "confidential"


Label = Annotated[str, Field(max_length=200)]


def _servers(names: tuple[str, ...]) -> list[str]:
    return [f"aws_instance.{name}" for name in names]


class StaysPrivate(Frozen):
    kind: Literal["stays_private"] = "stays_private"

    def __str__(self) -> str:
        return "keep everyone on the internet out"


class KeepsVersions(Frozen):
    kind: Literal["keeps_versions"] = "keeps_versions"

    def __str__(self) -> str:
        return "keep old versions of its objects"


class ExpiresAfter(Frozen):
    kind: Literal["expires_after"] = "expires_after"
    days: Days

    def __str__(self) -> str:
        return f"delete objects after {self.days} days"


class ExpiresEverything(Frozen):
    kind: Literal["expires_everything"] = "expires_everything"
    days: Days

    def __str__(self) -> str:
        return f"delete objects after {self.days} days, and old versions {self.days} days after they are replaced"


class ArchivesAfter(Frozen):
    kind: Literal["archives_after"] = "archives_after"
    days: Days

    def __str__(self) -> str:
        return f"move objects to Glacier after {self.days} days"


class OwnKey(Frozen):
    kind: Literal["own_key"] = "own_key"

    def __str__(self) -> str:
        return "use its own KMS key"


class SharedWith(Frozen):
    kind: Literal["shared_with"] = "shared_with"
    accounts: tuple[Account, ...]

    def __str__(self) -> str:
        return f"let AWS account {' and '.join(self.accounts)} read its objects, and use its own KMS key for that"


class ReceivesAccessLogs(Frozen):
    kind: Literal["receives_access_logs"] = "receives_access_logs"

    def __str__(self) -> str:
        return "let S3 write access logs to it, which rules out a KMS key"


class RunsEngine(Frozen):
    kind: Literal["runs_engine"] = "runs_engine"
    engine: Engine

    def __str__(self) -> str:
        return f"run {self.engine}"


class Port(Frozen):
    protocol: Literal["tcp", "udp"] = "tcp"
    number: int = Field(ge=1, le=65535)

    def __str__(self) -> str:
        return f"{self.protocol.upper()} port {self.number}"


class ServesWeb(Frozen):
    kind: Literal["serves_web"] = "serves_web"
    port: Port | None = None

    def __str__(self) -> str:
        return f"answer {self.port or 'HTTPS'} from the internet"


class StaysInside(Frozen):
    kind: Literal["stays_inside"] = "stays_inside"

    def __str__(self) -> str:
        return "stay unreachable from the internet"


class ReachedByServers(Frozen):
    kind: Literal["reached_by_servers"] = "reached_by_servers"
    port: int
    servers: tuple[Label, ...]
    kept_out: tuple[Label, ...] = ()

    def __str__(self) -> str:
        servers = " and ".join(_servers(self.servers))
        others = "".join(f" or {name}" for name in _servers(self.kept_out))
        return f"accept connections on port {self.port} from {servers} and not from the internet{others}"


class ReachedFromNetwork(Frozen):
    kind: Literal["reached_from_network"] = "reached_from_network"
    port: int

    def __str__(self) -> str:
        return f"accept connections on port {self.port} from inside its network and not from the internet"


class StoresFiles(Frozen):
    kind: Literal["stores_files"] = "stores_files"
    buckets: tuple[Label, ...]

    def __str__(self) -> str:
        return f"read and write files in {' and '.join(f'aws_s3_bucket.{name}' for name in self.buckets)}"


class ReachesStorage(Frozen):
    kind: Literal["reaches_storage"] = "reaches_storage"
    servers: tuple[Name, ...]

    def __str__(self) -> str:
        return f"let {' and '.join(_servers(self.servers))} reach S3"


class RecordsCalls(Frozen):
    kind: Literal["records_calls"] = "records_calls"

    def __str__(self) -> str:
        return "record to a bucket and with a key that CloudTrail is allowed to use"


class HasSubnets(Frozen):
    kind: Literal["has_subnets"] = "has_subnets"
    public: int
    private: int
    zones: int

    def __str__(self) -> str:
        public = f"{self.public} public and " if self.public else ""
        return f"have {public}{self.private} private subnets in {self.zones} zones"


class StaysIsolated(Frozen):
    kind: Literal["stays_isolated"] = "stays_isolated"

    def __str__(self) -> str:
        return "have no way in from the internet and no way out to it"


class HasAlias(Frozen):
    kind: Literal["has_alias"] = "has_alias"
    alias: Alias

    def __str__(self) -> str:
        return f"have the alias alias/{self.alias}"


class OpensTo(Frozen):
    kind: Literal["opens_to"] = "opens_to"
    accounts: tuple[Account, ...]

    def __str__(self) -> str:
        return f"let AWS account {' and '.join(self.accounts)} use it"


class GrantsRights(Frozen):
    kind: Literal["grants_rights"] = "grants_rights"

    def __str__(self) -> str:
        return "have a policy that allows what it is for"


Job = Annotated[
    StaysPrivate
    | KeepsVersions
    | ExpiresAfter
    | ExpiresEverything
    | ArchivesAfter
    | OwnKey
    | SharedWith
    | ReceivesAccessLogs
    | RunsEngine
    | ServesWeb
    | StaysInside
    | ReachedByServers
    | ReachedFromNetwork
    | StoresFiles
    | ReachesStorage
    | RecordsCalls
    | HasSubnets
    | StaysIsolated
    | HasAlias
    | OpensTo
    | GrantsRights,
    Field(discriminator="kind"),
]


class Duty(Frozen):
    address: str
    job: Job


class Part(Frozen):
    name: Name
    purpose: str = Field(max_length=120)

    @property
    def address(self) -> str:
        return f"{type(self).model_fields['type'].default}.{self.name}"


class Bucket(Part):
    type: Literal["aws_s3_bucket"] = "aws_s3_bucket"
    keeps_versions: bool = False
    expires_after_days: Days | None = None
    archives_after_days: Days | None = None
    own_key: bool = False
    read_by: tuple[Account, ...] = ()
    receives_access_logs: bool = False

    @model_validator(mode="after")
    def files_are_archived_before_they_go(self) -> Self:
        if self.archives_after_days and self.expires_after_days and self.archives_after_days >= self.expires_after_days:
            raise ValueError("files must move to the archive before they are deleted")
        return self


class Trail(Part):
    type: Literal["aws_cloudtrail"] = "aws_cloudtrail"
    keeps_versions: bool = False
    expires_after_days: Days | None = None


class Database(Part):
    type: Literal["aws_db_instance"] = "aws_db_instance"
    engine: Engine = "postgres"
    own_key: bool = False
    reached_by: tuple[Name, ...] | None = None


class Folder(Part):
    type: Literal["aws_efs_file_system"] = "aws_efs_file_system"
    own_key: bool = False
    reached_by: tuple[Name, ...] | None = None


class Server(Part):
    type: Literal["aws_instance"] = "aws_instance"
    open_to_internet: bool = False
    port: Port | None = None
    stores_in: tuple[Name, ...] = ()


class Subnets(Frozen):
    public: int = Field(default=1, ge=1, le=6)
    private: int = Field(default=2, ge=2, le=6)
    zones: int = Field(default=2, ge=2, le=3)


class Network(Part):
    type: Literal["aws_vpc"] = "aws_vpc"
    subnets: Subnets | None = None
    isolated: bool = False


class Key(Part):
    type: Literal["aws_kms_key"] = "aws_kms_key"
    alias: Alias | None = None
    used_by: tuple[Account, ...] = ()


class Role(Part):
    type: Literal["aws_iam_role"] = "aws_iam_role"
    used_by: tuple[Account, ...] = ()
    service: str | None = Field(default=None, pattern=r"^[a-z0-9.-]{1,60}\.amazonaws\.com$")
    reads_everything: bool = False


class Group(Part):
    type: Literal["aws_iam_group"] = "aws_iam_group"
    reads_everything: bool = False


class PasswordPolicy(Part):
    type: Literal["aws_iam_account_password_policy"] = "aws_iam_account_password_policy"


Required = Annotated[
    Bucket | Trail | Database | Folder | Server | Network | Key | Role | Group | PasswordPolicy,
    Field(discriminator="type"),
]


class Assumption(Frozen):
    field: str
    because: str


class Extra(Frozen):
    type: str = Field(pattern=r"^aws_[a-z0-9_]{1,80}$")
    name: Name
    asked: Label

    @property
    def address(self) -> str:
        return f"{self.type}.{self.name}"

    @property
    def id(self) -> str:
        return self.address


class AskedSetting(Frozen):
    address: str = Field(pattern=r"^aws_[a-z0-9_]{1,80}\.[a-z][a-z0-9_]{0,60}$")
    setting: str = Field(pattern=r"^[a-z][a-z0-9_]{0,60}$")
    value: str | None = Field(default=None, max_length=1000)
    asked: Label

    @property
    def id(self) -> str:
        return f"{self.address}.{self.setting}"

    @property
    def said(self) -> str:
        return f"{self.setting} = {self.value}" if self.value else self.setting


def _kept(address: str, part: Bucket | Trail) -> list[Duty]:
    jobs: list[Job] = [StaysPrivate()]
    if part.keeps_versions:
        jobs.append(KeepsVersions())
    if part.expires_after_days:
        expires = ExpiresEverything if part.keeps_versions else ExpiresAfter
        jobs.append(expires(days=part.expires_after_days))
    if isinstance(part, Bucket) and part.archives_after_days:
        jobs.append(ArchivesAfter(days=part.archives_after_days))
    return [Duty(address=address, job=job) for job in jobs]


class IntentSpec(Frozen):
    title: str = Field(pattern=r"^[a-z0-9]([a-z0-9-]{0,38}[a-z0-9])?$")
    resources: tuple[Required, ...] = Field(default=(), max_length=8)
    sensitivity: Sensitivity
    exposure: Literal["private"] = "private"
    region: Region
    assumptions: tuple[Assumption, ...] = ()
    left_out: tuple[str, ...] = Field(default=(), max_length=8)
    named_buckets: tuple[str, ...] = Field(default=(), max_length=16)
    declared: tuple[str, ...] = ()
    extras: tuple[Extra, ...] = Field(default=(), max_length=12)
    settings: tuple[AskedSetting, ...] = Field(default=(), max_length=24)

    @model_validator(mode="after")
    def names_are_unique(self) -> Self:
        if not self.resources and not self.declared and not self.extras:
            raise ValueError("a stack needs at least one resource")
        if len({item.name for item in self.resources}) != len(self.resources):
            raise ValueError("two resources share a name")
        return self

    @model_validator(mode="after")
    def names_belong_to_the_stack(self) -> Self:
        for item in self.resources:
            chosen = item.reached_by if isinstance(item, Database | Folder) else None
            if chosen is not None and (not chosen or not set(chosen) <= set(self.servers)):
                raise ValueError("only servers of this stack can reach it, and at least one must")
            if isinstance(item, Server) and not set(item.stores_in) <= {part.name for part in self.storage}:
                raise ValueError("a server can store files only in a bucket of this stack")
        return self

    @property
    def read_from_plan(self) -> bool:
        return not self.resources

    @property
    def servers(self) -> tuple[str, ...]:
        return tuple(item.name for item in self.resources if isinstance(item, Server))

    @property
    def storage(self) -> tuple[Bucket, ...]:
        return tuple(item for item in self.resources if isinstance(item, Bucket) and not item.receives_access_logs)

    @property
    def network(self) -> str:
        return next((item.name for item in self.resources if isinstance(item, Network)), "main")

    def was_added(self, part: Required) -> bool:
        return isinstance(part, Network) and any(item.field == part.name for item in self.assumptions)

    def is_isolated(self, part: Network) -> bool:
        online = any(isinstance(item, Server) and item.open_to_internet for item in self.resources)
        return part.isolated and not online

    def _network_jobs(self, part: Network) -> list[Job]:
        stores = tuple(item.name for item in self.resources if isinstance(item, Server) and item.stores_in)
        jobs: list[Job] = [ReachesStorage(servers=stores)] if stores else []
        alone = self.is_isolated(part)
        if alone:
            jobs.append(StaysIsolated())
        if (asked := part.subnets) is not None:
            jobs.append(HasSubnets(public=0 if alone else asked.public, private=asked.private, zones=asked.zones))
        return jobs

    def _reached(self, part: Database | Folder, port: int) -> Job:
        if not self.servers:
            return ReachedFromNetwork(port=port)
        chosen = part.reached_by or self.servers
        kept_out = tuple(name for name in self.servers if name not in chosen)
        return ReachedByServers(port=port, servers=chosen, kept_out=kept_out)

    def _own_key(self, part: Bucket | Database | Folder) -> list[Job]:
        return [OwnKey()] if part.own_key or self.sensitivity is Sensitivity.CONFIDENTIAL else []

    def has_own_key(self, part: Bucket) -> bool:
        return bool(part.read_by or self._own_key(part)) and not part.receives_access_logs

    def _jobs(self, part: Required) -> list[Job]:
        match part:
            case Bucket(receives_access_logs=True):
                return [ReceivesAccessLogs()]
            case Bucket(read_by=accounts) if accounts:
                return [SharedWith(accounts=accounts)]
            case Bucket():
                return self._own_key(part)
            case Database():
                port = DATABASE_PORTS[part.engine]
                return [RunsEngine(engine=part.engine), self._reached(part, port), *self._own_key(part)]
            case Folder():
                return [self._reached(part, FOLDER_PORT), *self._own_key(part)]
            case Server():
                files = [StoresFiles(buckets=part.stores_in)] if part.stores_in else []
                return [ServesWeb(port=part.port) if part.open_to_internet else StaysInside(), *files]
            case Network():
                return self._network_jobs(part)
            case Key(alias=alias, used_by=accounts):
                named: list[Job] = [HasAlias(alias=alias)] if alias else []
                return [*named, OpensTo(accounts=accounts)] if accounts else named
            case Trail():
                return [RecordsCalls()]
            case Role() | Group():
                return [GrantsRights()]
            case _:
                return []

    def duties(self, part: Required) -> tuple[Duty, ...]:
        own = [Duty(address=part.address, job=job) for job in self._jobs(part)]
        kept = _kept(f"aws_s3_bucket.{part.name}", part) if isinstance(part, Bucket | Trail) else []
        return (*kept, *own)


class Baseline(Frozen):
    resources: tuple[str, ...]
    duties: tuple[Duty, ...]
    accounts: tuple[str, ...]


class Choice(Frozen):
    id: str
    label: str


class Question(Frozen):
    id: str
    text: str
    choices: tuple[Choice, ...]


class Outside(Frozen):
    needs: tuple[str, ...]
    message: str
