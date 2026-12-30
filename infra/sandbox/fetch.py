import hashlib
import io
import json
import sys
import time
import urllib.error
import urllib.request
import zipfile
from http.client import HTTPException
from pathlib import Path

RELEASES = "https://releases.hashicorp.com"
PLATFORM = "linux_amd64"
SILENCE, PAUSE, PATIENCE = 60, 5, 10


def _go_on(url: str, body: bytearray) -> None:
    request = urllib.request.Request(url, headers={"Range": f"bytes={len(body)}-"} if body else {})
    with urllib.request.urlopen(request, timeout=SILENCE) as response:
        if response.status != 206:
            body.clear()
        while piece := response.read1(1 << 16):
            body += piece
        if response.length:
            raise ConnectionError("the connection ended early")


def download(url: str, sha256: str) -> bytes:
    """Goes on where a connection stopped, and gives up when nothing more arrives in ten tries."""
    body, stuck = bytearray(), 0
    while True:
        before = len(body)
        try:
            _go_on(url, body)
            break
        except (OSError, HTTPException) as error:
            stuck = 0 if len(body) > before else stuck + 1
            missing = isinstance(error, urllib.error.HTTPError) and error.code == 404
            if missing or stuck == PATIENCE:
                raise SystemExit(f"{url} cannot be read: {error}") from error
            print(f"{url} stopped after {len(body) >> 20} MB ({error}). Going on", file=sys.stderr, flush=True)
            time.sleep(PAUSE)
    found = hashlib.sha256(body).hexdigest()
    if found != sha256:
        raise SystemExit(f"{url} has checksum {found}, expected {sha256}")
    return bytes(body)


def unpack(name: str, version: str, sha256: str, target: Path) -> None:
    url = f"{RELEASES}/{name}/{version}/{name}_{version}_{PLATFORM}.zip"
    archive = download(url, sha256)
    target.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(io.BytesIO(archive)) as bundle:
        bundle.extractall(target)
    for path in target.iterdir():
        path.chmod(0o755)


def main(versions: Path, out: Path) -> None:
    pins = json.loads(versions.read_text())
    unpack("terraform", pins["terraform"]["version"], pins["terraform"][PLATFORM], out / "bin")
    for source, pin in pins["providers"].items():
        name = f"terraform-provider-{source.split('/')[1]}"
        home = out / "providers/registry.terraform.io" / source / pin["version"] / PLATFORM
        unpack(name, pin["version"], pin[PLATFORM], home)


if __name__ == "__main__":
    if len(sys.argv) == 4:
        Path(sys.argv[3]).write_bytes(download(sys.argv[1], sys.argv[2]))
    else:
        main(Path(sys.argv[1]), Path(sys.argv[2]))
