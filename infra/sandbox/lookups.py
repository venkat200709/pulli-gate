import json
import re
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs
from xml.sax.saxutils import escape

EC2 = "http://ec2.amazonaws.com/doc/2016-11-15/"
STS = "https://sts.amazonaws.com/doc/2011-06-15/"
ACCOUNT = "000000000000"


def filters(query):
    index = 1
    while f"Filter.{index}.Name" in query:
        yield query[f"Filter.{index}.Name"][0], query.get(f"Filter.{index}.Value.1", [""])[0]
        index += 1


def caller(query, region):
    return STS, (
        f"<GetCallerIdentityResult><Arn>arn:aws:iam::{ACCOUNT}:user/offline</Arn>"
        f"<UserId>OFFLINE</UserId><Account>{ACCOUNT}</Account></GetCallerIdentityResult>"
    )


def zones(query, region):
    items = "".join(
        f"<item><zoneName>{region}{letter}</zoneName><zoneId>{region}-az{number}</zoneId>"
        f"<zoneState>available</zoneState><regionName>{region}</regionName><zoneType>availability-zone</zoneType>"
        f"<optInStatus>opt-in-not-required</optInStatus><groupName>{region}</groupName></item>"
        for number, letter in enumerate("abc", 1)
    )
    return EC2, f"<availabilityZoneInfo>{items}</availabilityZoneInfo>"


def images(query, region):
    wanted = dict(filters(query))
    name = escape(wanted.get("name", "offline-image").replace("*", "offline"))
    return EC2, (
        "<imagesSet><item><imageId>ami-00000000000000000</imageId>"
        f"<name>{name}</name><imageState>available</imageState><imageOwnerId>{ACCOUNT}</imageOwnerId>"
        "<isPublic>true</isPublic><imageType>machine</imageType><architecture>x86_64</architecture>"
        "<creationDate>2026-01-01T00:00:00.000Z</creationDate><rootDeviceType>ebs</rootDeviceType>"
        "<rootDeviceName>/dev/xvda</rootDeviceName><virtualizationType>hvm</virtualizationType></item></imagesSet>"
    )


def networks(query, region):
    return EC2, (
        "<vpcSet><item><vpcId>vpc-00000000000000000</vpcId><state>available</state>"
        f"<cidrBlock>172.31.0.0/16</cidrBlock><isDefault>true</isDefault><ownerId>{ACCOUNT}</ownerId>"
        "<instanceTenancy>default</instanceTenancy><dhcpOptionsId>dopt-0</dhcpOptionsId></item></vpcSet>"
    )


def network_attribute(query, region):
    name = query["Attribute"][0]
    return EC2, f"<vpcId>vpc-00000000000000000</vpcId><{name}><value>true</value></{name}>"


def subnets(query, region):
    items = "".join(
        f"<item><subnetId>subnet-0000000000000000{number}</subnetId><state>available</state>"
        f"<vpcId>vpc-00000000000000000</vpcId><cidrBlock>172.31.{number * 16}.0/20</cidrBlock>"
        f"<availabilityZone>{region}{letter}</availabilityZone><defaultForAz>true</defaultForAz></item>"
        for number, letter in enumerate("abc")
    )
    return EC2, f"<subnetSet>{items}</subnetSet>"


ANSWERS = {
    "GetCallerIdentity": caller,
    "DescribeAvailabilityZones": zones,
    "DescribeImages": images,
    "DescribeVpcs": networks,
    "DescribeVpcAttribute": network_attribute,
    "DescribeSubnets": subnets,
}


class Lookups(BaseHTTPRequestHandler):
    def do_POST(self):
        body = self.rfile.read(int(self.headers.get("Content-Length", 0))).decode()
        query = parse_qs(body)
        action = query.get("Action", [self.headers.get("X-Amz-Target", self.path)])[0]
        self.answer(action, query)

    def do_GET(self):
        self.answer(f"GET {self.path}", {})

    def region(self):
        scope = re.search(r"Credential=[^/]+/\d+/([a-z0-9-]+)/", self.headers.get("Authorization", ""))
        return scope[1] if scope else "us-east-1"

    def answer(self, action, query):
        if action in ANSWERS:
            namespace, inner = ANSWERS[action](query, self.region())
            status, body = 200, f'<{action}Response xmlns="{namespace}">{inner}</{action}Response>'
        elif "X-Amz-Target" in self.headers:
            status = 400
            body = json.dumps({"__type": "NotAvailableOffline", "message": f"{action} needs a real AWS account"})
        else:
            status = 400
            body = (
                "<Response><Errors><Error><Code>NotAvailableOffline</Code>"
                f"<Message>{escape(action)} needs a real AWS account</Message></Error></Errors></Response>"
            )
        payload = body.encode()
        self.send_response(status)
        self.send_header("Content-Type", "text/xml" if body.startswith("<") else "application/x-amz-json-1.1")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def log_message(self, *_):
        return


def serve():
    server = ThreadingHTTPServer(("127.0.0.1", 0), Lookups)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return f"http://127.0.0.1:{server.server_port}"
