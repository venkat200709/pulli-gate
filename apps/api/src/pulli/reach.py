from collections.abc import Iterator
from ipaddress import ip_network
from typing import Any

from pulli.intent import Port
from pulli.plan import Plan, attached, linked, managed, values_of
from pulli.shapes import Frozen

WEB = Port(number=443)
NUMBER_OF = {"tcp": "6", "udp": "17"}
WAYS_OUT = {"aws_internet_gateway", "aws_nat_gateway", "aws_egress_only_internet_gateway"}


class Opening(Frozen):
    protocol: str
    first: int
    last: int
    ranges: tuple[str, ...]
    groups: tuple[str, ...]

    def covers(self, port: int, protocol: str = "tcp") -> bool:
        spoken = {protocol, NUMBER_OF[protocol]}
        return self.protocol in {"-1", "all"} or (self.protocol in spoken and self.first <= port <= self.last)

    @property
    def ports(self) -> str:
        if self.protocol in {"-1", "all"} or (self.first, self.last) == (0, 65535):
            return "any"
        return str(self.first) if self.first == self.last else f"{self.first} to {self.last}"

    @property
    def public(self) -> bool:
        return not all(map(_inside, self.ranges))

    @property
    def internal(self) -> bool:
        return any(map(_inside, self.ranges))


def _inside(text: str) -> bool:
    try:
        return ip_network(text, strict=False).is_private
    except ValueError:
        return False


def _opening(rule: dict[str, Any], groups: list[str]) -> Opening:
    ranges = [
        *(rule.get("cidr_blocks") or []),
        *(rule.get("ipv6_cidr_blocks") or []),
        *(rule.get("prefix_list_ids") or []),
        *filter(None, (rule.get("cidr_ipv4"), rule.get("cidr_ipv6"), rule.get("prefix_list_id"))),
    ]
    return Opening(
        protocol=str(rule.get("ip_protocol") or rule.get("protocol") or "-1").lower(),
        first=int(rule.get("from_port") or 0),
        last=int(rule.get("to_port") or 0),
        ranges=tuple(ranges),
        groups=tuple(groups),
    )


def openings_of(plan: Plan, group: str) -> Iterator[Opening]:
    ids = {name: values_of(plan, name).get("id") for name in linked(plan, group, "ingress.security_groups")}
    for rule in values_of(plan, group).get("ingress") or []:
        yield _opening(rule, [name for name, found in ids.items() if found in (rule.get("security_groups") or [])])
    for item in attached(plan, "aws_vpc_security_group_ingress_rule.security_group_id", group):
        yield _opening(item["values"], linked(plan, item["address"], "referenced_security_group_id"))
    for item in attached(plan, "aws_security_group_rule.security_group_id", group):
        if item["values"].get("type") == "ingress":
            yield _opening(item["values"], linked(plan, item["address"], "source_security_group_id"))


def _homes(plan: Plan, address: str) -> list[tuple[str, str]]:
    if address.startswith("aws_efs_file_system."):
        targets = attached(plan, "aws_efs_mount_target.file_system_id", address)
        return [(item["address"], "security_groups") for item in targets]
    beside = attached(plan, "aws_network_interface_sg_attachment.network_interface_id", address)
    own = [(address, "vpc_security_group_ids"), (address, "security_groups")]
    return own + [(item["address"], "security_group_id") for item in beside]


def groups_of(plan: Plan, address: str) -> list[str]:
    found = [group for home, path in _homes(plan, address) for group in linked(plan, home, path)]
    return list(dict.fromkeys(found))


def doors_of(plan: Plan, address: str) -> list[Opening]:
    return [opening for group in groups_of(plan, address) for opening in openings_of(plan, group)]


def from_servers(plan: Plan, address: str, port: int, servers: tuple[str, ...], kept_out: tuple[str, ...] = ()) -> bool:
    doors = [item for item in doors_of(plan, address) if item.covers(port)]
    reached = {group for item in doors for group in item.groups}

    def gets_in(name: str) -> bool:
        return bool(reached & set(groups_of(plan, f"aws_instance.{name}")))

    others = any(map(gets_in, kept_out)) or (bool(kept_out) and any(item.internal for item in doors))
    return all(map(gets_in, servers)) and not others and not any(item.public for item in doors)


def from_network(plan: Plan, address: str, port: int) -> bool:
    doors = [item for item in doors_of(plan, address) if item.covers(port)]
    return any(item.internal or item.groups for item in doors) and not any(item.public for item in doors)


def _has_address(plan: Plan, address: str) -> bool:
    given = values_of(plan, address).get("associate_public_ip_address")
    subnets = [values_of(plan, name) for name in linked(plan, address, "subnet_id")]
    by_default = not subnets or any(item.get("map_public_ip_on_launch") is True for item in subnets)
    beside = attached(plan, "aws_eip.instance", address) + attached(plan, "aws_eip_association.instance_id", address)
    return given is True or bool(beside) or (given is None and by_default)


def _leads_out(plan: Plan, subnet: str) -> bool:
    places = attached(plan, "aws_route_table_association.subnet_id", subnet)
    tables = [name for item in places for name in linked(plan, item["address"], "route_table_id")]
    gateways = {item["address"] for item in managed(plan) if item["type"] == "aws_internet_gateway"}
    routes = [name for table in tables for name in linked(plan, table, "route.gateway_id")]
    for table in tables:
        for item in attached(plan, "aws_route.route_table_id", table):
            routes += linked(plan, item["address"], "gateway_id")
    return bool(gateways & set(routes))


def _online(plan: Plan, address: str) -> bool:
    return any(_leads_out(plan, subnet) for subnet in linked(plan, address, "subnet_id"))


def has_subnets(plan: Plan, network: str, public: int, private: int, zones: int) -> bool:
    found = attached(plan, "aws_subnet.vpc_id", network)
    online = sum(_leads_out(plan, item["address"]) for item in found)
    used = {str(item["values"].get("availability_zone")) for item in found}
    return online >= public and len(found) - online >= private and len(used) >= zones


def is_isolated(plan: Plan) -> bool:
    return not any(item["type"] in WAYS_OUT for item in managed(plan))


def _reachable(plan: Plan, address: str) -> bool:
    if address.startswith("aws_db_instance."):
        return values_of(plan, address).get("publicly_accessible") is True
    return _has_address(plan, address) and _online(plan, address)


def public_doors(plan: Plan, address: str) -> list[Opening]:
    return [item for item in doors_of(plan, address) if item.public] if _reachable(plan, address) else []


def doors_nobody_reaches(plan: Plan, address: str) -> list[Opening]:
    return [] if _reachable(plan, address) else [item for item in doors_of(plan, address) if item.public]


def doors_from(plan: Plan, server: str, address: str) -> list[Opening]:
    groups = set(groups_of(plan, server))
    return [item for item in doors_of(plan, address) if groups & set(item.groups) or item.internal]


def _tables(plan: Plan, address: str) -> set[str]:
    found: set[str] = set()
    for subnet in linked(plan, address, "subnet_id"):
        chosen = attached(plan, "aws_route_table_association.subnet_id", subnet)
        homes = [(item["address"], "route_table_id") for item in chosen]
        homes = homes or [(network, "main_route_table_id") for network in linked(plan, subnet, "vpc_id")]
        found |= {str(values_of(plan, home).get(path)) for home, path in homes}
    return found


def stores_files_from(plan: Plan, network: str, address: str) -> bool:
    if _has_address(plan, address) and _online(plan, address):
        return True
    doors = [
        item["values"]
        for item in attached(plan, "aws_vpc_endpoint.vpc_id", network)
        if str(item["values"].get("service_name")).endswith(".s3")
        and item["values"].get("vpc_endpoint_type") in {None, "Gateway"}
    ]
    tables = _tables(plan, address)
    return bool(tables) and any(tables <= set(item.get("route_table_ids") or []) for item in doors)


def serves_web(plan: Plan, address: str, port: Port | None = None) -> bool:
    asked = port or WEB
    opened = any(item.public and item.covers(asked.number, asked.protocol) for item in doors_of(plan, address))
    return opened and _has_address(plan, address) and _online(plan, address)


def _other_cards(plan: Plan, address: str) -> bool:
    inside = any(values_of(plan, address).get(name) for name in ("network_interface", "primary_network_interface"))
    return inside or bool(attached(plan, "aws_network_interface_attachment.instance_id", address))


def stays_inside(plan: Plan, address: str) -> bool:
    reachable = _has_address(plan, address) or _other_cards(plan, address)
    return not reachable and not any(item.public for item in doors_of(plan, address))
