#!/usr/bin/env python3
"""Create missing project files for one local engine. Never rewrite user settings."""

import argparse
import os
import subprocess
import sys
from pathlib import Path

import yaml

from agent_stack.config import check_bundle_schema, read_yaml, resolve
from agent_stack.nemoclaw import endpoint


def initialize(root, engine, context, socket):
    native, toolkit, env = (root / name for name in ("nemoclaw.yaml", "toolkit.yaml", ".env"))
    for path in (native, toolkit, env):
        if path.is_symlink() or (path.exists() and not path.is_file()):
            raise ValueError(f"Expected a regular file at {path}")
    if not native.exists() and any(
        (root / p).exists() for p in ("config.yaml", "config.local.yaml")
    ):
        raise ValueError("Legacy configuration found. Follow docs/migration.md first.")
    if env.exists() and env.stat().st_mode & 0o077:
        raise ValueError("Restrict the existing credentials file with chmod 600 .env and retry.")

    if context:
        socket = subprocess.check_output(
            ["docker", "context", "inspect", context, "--format", "{{.Endpoints.docker.Host}}"],
            text=True,
        ).strip()
        if not socket:
            raise ValueError("Missing Docker context endpoint. Check docker context ls.")
    doc = read_yaml(native if native.exists() else root / "nemoclaw.yaml.example")
    target = doc["spec"]["gateway"]["target"]
    if not native.exists():
        target[engine] = target.pop("docker")
    if set(target) != {engine}:
        raise ValueError("Existing gateway uses another engine. See docs/migration.md.")
    settings = target[engine]
    existing = settings.get("engine")
    if socket and existing and existing != socket:
        raise ValueError("Requested socket conflicts with nemoclaw.yaml. Keep the original engine.")
    if socket:
        settings["engine"] = socket
    companion = toolkit if toolkit.exists() else root / "toolkit.yaml.example"
    config = resolve(doc, read_yaml(companion))
    selected = endpoint(config)
    if native.exists() and not existing:
        raise ValueError(f"Set spec.gateway.target.{engine}.engine to {selected} in nemoclaw.yaml.")
    settings["engine"] = selected
    check_bundle_schema(doc)
    for path, template in ((native, None), (toolkit, companion), (env, root / ".env.example")):
        if path.exists():
            print(f"Kept {path.name}")
            continue
        contents = template.read_text() if template else yaml.safe_dump(doc, sort_keys=False)
        with os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w") as stream:
            stream.write(contents)
        print(f"Created {path.name}")
    print(f"Gateway engine {engine} at {selected}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--engine", choices=["docker", "podman"], default="docker")
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--context", help="Docker context name")
    group.add_argument("--socket", help="local unix:/// socket address")
    args = parser.parse_args()
    if args.context and args.engine != "docker":
        parser.error("--context requires Docker")
    try:
        initialize(Path(__file__).resolve().parents[1], args.engine, args.context, args.socket)
    except (KeyError, TypeError, AttributeError):
        sys.exit("Invalid gateway settings. Compare nemoclaw.yaml with the native example.")
    except (OSError, ValueError, subprocess.CalledProcessError) as exc:
        sys.exit(str(exc))


if __name__ == "__main__":
    main()
