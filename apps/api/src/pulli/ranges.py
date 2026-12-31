import re
from ipaddress import IPv4Network, ip_network
from itertools import combinations

from pulli import hcl

LITERAL = re.compile(r'(?<=")\d{1,3}(?:\.\d{1,3}){3}/\d{1,2}(?=")')
SMALLEST = 28


def network(text: str) -> IPv4Network | None:
    try:
        found = ip_network(text.strip().strip('"'))
    except ValueError:
        return None
    return found if isinstance(found, IPv4Network) else None


def _own(block: hcl.Block) -> IPv4Network | None:
    place = hcl.settings(block.text).get("cidr_block")
    return network(block.text[place[0] : place[1]]) if place else None


def _shifted(inside: IPv4Network, before: IPv4Network, after: IPv4Network) -> IPv4Network:
    offset = int(inside.network_address) - int(before.network_address)
    return IPv4Network((int(after.network_address) + offset, inside.prefixlen))


def _laid_out(parts: list[IPv4Network], before: IPv4Network, after: IPv4Network) -> dict[IPv4Network, IPv4Network]:
    if all(part.prefixlen > after.prefixlen for part in parts):
        shifted = {part: _shifted(part, before, after) for part in parts}
        if all(new.subnet_of(after) for new in shifted.values()):
            return shifted
    whole = [part for part in parts if not any(part != other and part.subnet_of(other) for other in parts)]
    prefix = min(after.prefixlen + (len(whole) - 1).bit_length(), 32)
    places = dict(zip(whole, after.subnets(new_prefix=prefix), strict=False))
    return {part: new for part in parts for home, new in places.items() if part.subnet_of(home)}


def moved(code: str, before: IPv4Network, after: IPv4Network) -> str:
    found = {inside for literal in LITERAL.findall(code) if (inside := network(literal))}
    parts = sorted(item for item in found if item != before and item.subnet_of(before))
    places = {before: after} | (_laid_out(parts, before, after) if parts else {})

    def one(literal: re.Match[str]) -> str:
        inside = network(literal[0])
        return str(places[inside]) if inside and inside in places else literal[0]

    return LITERAL.sub(one, code)


def settled(code: str) -> str:
    blocks = hcl.blocks(code)
    for home in [block for block in blocks if block.labels[:1] == ("aws_vpc",)]:
        inside = [
            block for block in blocks if block.labels[:1] == ("aws_subnet",) and hcl.mentions(block, home.address)
        ]
        own, parts = _own(home), sorted({part for block in inside if (part := _own(block))})
        if own is None or not parts or all(part.subnet_of(own) for part in parts):
            continue
        near = IPv4Network((int(parts[0].network_address), own.prefixlen), strict=False)
        places = _laid_out(parts, near, own)
        for block in inside:
            if (part := _own(block)) and part in places:
                code = code.replace(block.text, block.text.replace(f'"{part}"', f'"{places[part]}"'), 1)
    return code


def impossible(code: str) -> list[str]:
    networks: dict[str, IPv4Network] = {}
    subnets: dict[str, tuple[str, IPv4Network]] = {}
    blocks = hcl.blocks(code)
    for block in blocks:
        if block.kind == "resource" and (own := _own(block)):
            if block.labels[0] == "aws_vpc":
                networks[block.address] = own
            if block.labels[0] == "aws_subnet":
                home = next(
                    (it.address for it in blocks if hcl.mentions(block, it.address) and it.labels[:1] == ("aws_vpc",)),
                    "",
                )
                subnets[block.address] = (home, own)
    found = [
        f"{name} is outside the addresses of {home}"
        for name, (home, own) in subnets.items()
        if home in networks and not own.subnet_of(networks[home])
    ]
    found += [f"{name} is smaller than AWS allows" for name, (_, own) in subnets.items() if own.prefixlen > SMALLEST]
    return found + [
        f"{one} and {other} share addresses"
        for (one, (home, mine)), (other, (beside, theirs)) in combinations(subnets.items(), 2)
        if home == beside and mine.overlaps(theirs)
    ]
