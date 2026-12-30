import hashlib
import io
import json
import sys
import urllib.request
import zipfile
from pathlib import Path

RELEASES = "https://releases.hashicorp.com"
PLATFORM = "linux_amd64"


def unpack(name: str, version: str, sha256: str, target: Path) -> None:
    url = f"{RELEASES}/{name}/{version}/{name}_{version}_{PLATFORM}.zip"
    with urllib.request.urlopen(url, timeout=120) as response:
        archive = response.read()
    found = hashlib.sha256(archive).hexdigest()
    if found != sha256:
        raise SystemExit(f"{url} has checksum {found}, expected {sha256}")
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
    main(Path(sys.argv[1]), Path(sys.argv[2]))
