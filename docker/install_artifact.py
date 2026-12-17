"""Install official release assets, verifying their published SHA-256 sidecar."""

import hashlib
import json
import platform
import shutil
import subprocess
import sys
import tarfile
import tempfile
import urllib.request
from pathlib import Path


def download(url):
    with urllib.request.urlopen(url, timeout=120) as response:
        return response.read()


def main(kind, version, destination):
    arch = {"aarch64": "arm64", "x86_64": "amd64"}[platform.machine()]
    if kind == "openshell":
        repo, tag = "NVIDIA/OpenShell", f"v{version}"
        metadata = json.loads(download(f"https://api.github.com/repos/{repo}/releases/tags/{tag}"))
        names = [
            a["name"]
            for a in metadata["assets"]
            if a["name"].startswith("openshell_") and a["name"].endswith(f"_{arch}.deb")
        ]
        if len(names) != 1:
            raise RuntimeError("Cannot identify the OpenShell CLI Debian asset")
        name = names[0]
        checksums = download(
            f"https://github.com/{repo}/releases/download/{tag}/openshell-checksums-sha256.txt"
        ).decode()
        expected = next(
            line.split()[0]
            for line in checksums.splitlines()
            if line.split()[-1].lstrip("*") == name
        )
    else:
        repo, tag = "NVIDIA/NeMo-Relay-Plugins", f"switchyard-plugin-{version}"
        cpu = {"amd64": "x86_64", "arm64": "arm64"}[arch]
        name = f"{tag}-linux-{cpu}.tar.gz"
        expected = (
            download(f"https://github.com/{repo}/releases/download/{tag}/{name}.sha256")
            .decode()
            .split()[0]
        )
    payload = download(f"https://github.com/{repo}/releases/download/{tag}/{name}")
    if hashlib.sha256(payload).hexdigest() != expected:
        raise RuntimeError(f"Checksum mismatch: {name}")
    with tempfile.TemporaryDirectory() as temp:
        archive = Path(temp) / name
        archive.write_bytes(payload)
        if kind == "openshell":
            subprocess.run(["dpkg-deb", "-x", str(archive), temp + "/extracted"], check=True)
            binary = next((Path(temp) / "extracted").rglob("bin/openshell"))
            shutil.copy2(binary, Path(destination) / "bin/openshell")
        else:
            with tarfile.open(archive) as bundle:
                bundle.extractall(temp + "/extracted", filter="data")
            manifests = list((Path(temp) / "extracted").rglob("relay-plugin.toml"))
            if len(manifests) != 1:
                raise RuntimeError("Expected one plugin manifest")
            shutil.copytree(manifests[0].parent, destination, dirs_exist_ok=True)


if __name__ == "__main__":
    main(*sys.argv[1:])
