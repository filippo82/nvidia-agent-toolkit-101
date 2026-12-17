"""Preview or perform one explicitly selected cleanup operation."""

import argparse
import fcntl
import hashlib
import json
import os
import platform
import re
import shutil
import stat
import subprocess
import sys
import uuid
from contextlib import ExitStack
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TAG = "v" + (ROOT / "src/agent_stack/nemoclaw.version").read_text().strip()
RELEASE = re.compile(r"v[0-9]+\.[0-9]+\.[0-9]+")
MANIFEST = ".agent-toolkit-101.manifest"


class Blocked(Exception):
    """A message safe to include in machine-readable output."""


def require(condition, message):
    if not condition:
        raise Blocked(message)


def command(args, failure):
    # Never forward raw provider, engine or lifecycle output to automation logs.
    result = subprocess.run(args, capture_output=True, text=True)
    require(result.returncode == 0, failure)
    return result.stdout.strip()


def regular_path(path):
    require(path.resolve() == path, f"Refusing a redirected path: {path}")
    return path


def read_uid(out):
    value = regular_path(out / "uid").read_text().strip()
    require(
        re.fullmatch("[0-9a-f-]{36}", value)
        and str(uuid.UUID(value)) == value
        and uuid.UUID(value).int,
        "Invalid project UID.",
    )
    return value


def bundle_files(dest):
    """Recreate the manifest from disk. Never take deletion paths from the manifest."""
    host = (platform.system(), platform.machine())
    arch = {
        ("Darwin", "arm64"): "darwin_arm64",
        ("Linux", "x86_64"): "linux_amd64",
        ("Linux", "arm64"): "linux_arm64",
        ("Linux", "aarch64"): "linux_arm64",
    }.get(host)
    require(arch, "Unsupported NemoClaw platform.")
    marker = regular_path(dest / MANIFEST)
    require(marker.is_file(), "Unmarked installation. Review it manually in docs/cleanup.md.")
    require(dest.stat().st_uid == os.getuid(), "Bundle belongs to another user.")
    lines = marker.read_text().splitlines()
    require(lines and lines[0] == f"agent-toolkit-101 {TAG} {arch}", "Wrong bundle manifest.")
    require({p.name for p in dest.iterdir()} == {"dist", MANIFEST}, "Unexpected bundle contents.")
    dist = regular_path(dest / "dist")
    require(dist.is_dir() and {p.name for p in dist.iterdir()} == {arch}, "Unexpected platform.")
    dirs, files, records = [], [], []

    def visit(path):
        info = path.lstat()
        name = str(path.relative_to(dest))
        require(info.st_uid == os.getuid() and "\n" not in name, "Unexpected bundle entry.")
        if stat.S_ISDIR(info.st_mode):
            require(info.st_dev == dest.stat().st_dev, "Unexpected mount in the bundle.")
            dirs.append(path)
            records.append(name)
            for child in path.iterdir():
                visit(child)
        elif stat.S_ISREG(info.st_mode):
            digest = hashlib.sha256()
            with path.open("rb") as stream:
                for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                    digest.update(chunk)
            records.append(f"{digest.hexdigest()}  {name}")
            files.append(path)
        elif stat.S_ISLNK(info.st_mode):
            require(dist in path.resolve(strict=True).parents, "External link in bundle.")
            records.append(f"link {name} -> {os.readlink(path)}")
            files.append(path)
        else:
            raise Blocked("Unexpected file type in bundle.")

    visit(dist)
    require(sorted(lines[1:]) == sorted(records), "Bundle changed. Review it manually.")
    binary = dist / arch / "bin" / "nemoclaw"
    require(binary in files and os.access(binary, os.X_OK), "Missing NemoClaw executable.")
    return binary, files, dirs


def check_retired(out, binary, apply, notes, locks):
    """A missing applied record alone cannot rule out an interrupted deployment."""
    regular_path(out)
    lock = regular_path(out / "operation.lock")
    if lock.exists():
        handle = locks.enter_context(lock.open("rb"))
        try:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise Blocked(f"Project {out.name} is busy.") from None
    for name in ("applied.json", "stopped"):
        require(not regular_path(out / name).exists(), f"Retire project {out.name} first.")
    state = regular_path(out / "state")
    if regular_path(out / "runtime-id").exists():
        require(state.is_dir(), "Runtime recorded without native state. Inspect it manually.")
    if state.exists():
        require(state.is_dir() and lock.is_file(), "Incomplete state. Inspect it manually.")
        read_uid(out)
        notes.append(f"{out.name}: require an empty native destruction plan on apply.")
        if apply:
            require(
                command([binary, "--version"], "Cannot verify NemoClaw.") == f"nemoclaw {TAG[1:]}",
                f"Restore NemoClaw {TAG} to check retained state.",
            )
            plan = command(
                [
                    binary,
                    "plan",
                    "--destroy",
                    "--state-dir",
                    state,
                    "--non-interactive",
                    "-o",
                    "json",
                    "--progress",
                    "off",
                ],
                "Cannot verify retained state. Keep the bundle and inspect the native plan.",
            )
            result = json.loads(plan)
            require(
                result.get("outcome") == "planned"
                and result.get("changes") == []
                and not result.get("deferred"),
                f"Unresolved resources in {out.name}. Keep the bundle and recover first.",
            )


def list_bundles(parent):
    """Discover version directories without executing or trusting their contents."""
    if not parent.exists():
        return {}
    return {
        path.name: str(path)
        for path in sorted(parent.iterdir())
        if RELEASE.fullmatch(path.name) and not path.is_symlink() and path.is_dir()
    }


def remove_fish_path(directory):
    """Let fish update its own universal variable, preserving the order of other entries."""
    config = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
    if not (config / "fish/fish_variables").is_file():
        return "absent"
    fish = shutil.which("fish")
    if not fish:
        return "manual"
    # --no-config also disables universal variables. Run fish only after verified
    # removal. Never use indices from a global variable to edit the universal one.
    script = """
        if set -qg fish_user_paths
            exit 1
        end
        set -l result absent
        while set -l index (contains -i -- "$argv[1]" $fish_user_paths)
            set -eU fish_user_paths[$index]; or exit 1
            set result removed
        end
        echo $result
    """
    result = subprocess.run(
        [fish, "-c", script, directory],
        capture_output=True,
        text=True,
        stdin=subprocess.DEVNULL,
        timeout=10,
    )
    status = result.stdout.strip()
    if result.returncode or status not in ("absent", "removed"):
        return "manual"
    return status


def uninstall(args, report, runtime, dest):
    notes = report["notes"]
    if args.apply:
        require(
            args.confirm == TAG and args.confirm_unshared,
            f"Require --confirm {TAG} --confirm-unshared.",
        )
    if not dest.exists():
        notes.append("Bundle already absent.")
        return
    require(dest.is_dir(), "Unexpected bundle path.")
    binary, files, dirs = bundle_files(dest)
    report["version"] = TAG
    report["verified_files"] = len(files)
    report["fish_path"] = str(binary.parent)
    notes.append("Check all other checkouts and users of this bundle before confirming.")
    with ExitStack() as locks:
        if runtime.exists():
            for out in sorted(runtime.iterdir()):
                if out.is_dir() or out.is_symlink():
                    check_retired(out, binary, args.apply, notes, locks)
        if args.apply:
            # Native checks can take time. Verify the exact inventory again before removal.
            _, files, dirs = bundle_files(dest)
            for path in files:
                path.unlink()
                report["changed"] = True
            for path in reversed(dirs):
                path.rmdir()
            (dest / MANIFEST).unlink()
            dest.rmdir()
            report["installed"] = False
            report["bundle_versions"].pop(TAG, None)
    if args.apply:
        try:
            report["fish_user_paths"] = remove_fish_path(binary.parent)
        except (OSError, ValueError, subprocess.SubprocessError):
            report["fish_user_paths"] = "manual"
        if report["fish_user_paths"] == "manual":
            notes.append("Bundle removed. Check fish_user_paths manually. See docs/cleanup.md.")
    else:
        notes.append(
            "On uninstall, remove only the exact fish_path from universal fish_user_paths."
        )
    notes.append(
        "After uninstall, remove any matching startup line from ~/.zshrc, ~/.bashrc or "
        "config.fish. Open a new shell and run command -v nemoclaw."
    )


def viewer(engine, project):
    failure = "Cannot verify the dashboard. Check your engine socket and viewer."
    cid = command(
        [*engine, "ps", "--no-trunc", "--quiet", "--filter", f"label=toolkit.viewer={project}"],
        failure,
    )
    if not cid:
        return None
    require(re.fullmatch("[a-f0-9]{64}", cid), "Ambiguous viewer identity.")
    (info,) = json.loads(command([*engine, "container", "inspect", cid], failure))
    binds = {m["Destination"]: m["Source"] for m in info["Mounts"]}
    require(
        info["Name"].lstrip("/") == project + "-viewer"
        and info["Config"]["Labels"]["toolkit.viewer"] == project
        and binds.get("/usr/share/nginx/html") == str(ROOT / "web")
        and binds.get("/usr/share/nginx/html/reports") == str(ROOT / "artifacts"),
        "Viewer does not belong to this checkout.",
    )
    return cid


def labeled_resources(engine, uid):
    """List possible retained objects for review. A label alone never authorizes removal."""
    owner = f"label=nemoclaw.nvidia.com/uid={uid}"
    objects = {}
    for kind in ("container", "volume", "network"):
        args = [*engine, kind, "ls"]
        if kind == "container":
            args.append("--all")
        fields = "{{.Names}}" if kind == "container" else "{{.Name}}"
        objects[kind] = command(
            [*args, "--filter", owner, "--format", fields],
            f"Cannot list {kind} objects. Check the original engine and socket.",
        ).splitlines()
    return objects


def image_tags(engine, project, build):
    fingerprint = build["fingerprint"]
    require(re.fullmatch("[0-9a-f]{64}", fingerprint), "Invalid build fingerprint.")
    failure = "Cannot verify local images. Check the recorded engine."
    listing = command([*engine, "image", "ls", "--format", "{{.Repository}}:{{.Tag}}"], failure)
    available = set(listing.splitlines())
    tags = {}
    for role in ("agent", "gym", "verifier"):
        tag = f"{project}-nc-{role}:{fingerprint[:12]}"
        if engine[0] == "podman":
            tag = "localhost/" + tag
        if tag not in available:
            continue
        (image,) = json.loads(command([*engine, "image", "inspect", tag], failure))
        actual = image.get("Id") or image["ID"]
        expected = build["images"][role]
        require(
            re.fullmatch("(sha256:)?[0-9a-f]{64}", expected) and actual == expected,
            f"Image identity changed for {tag}.",
        )
        require(
            not command([*engine, "ps", "-aq", "--filter", f"ancestor={tag}"], failure),
            f"Container still uses {tag}.",
        )
        tags[tag] = expected
    return tags


def remove_images(args, report, out, engine, build):
    with ExitStack() as locks:
        check_retired(out, "nemoclaw", args.apply, report["notes"], locks)
        tags = image_tags(engine, report["project"], build)
        report["images"] = tags
        if not tags:
            report["notes"].append("No recorded tags remain on this engine.")
        if args.apply:
            for tag, expected in tags.items():
                (info,) = json.loads(
                    command([*engine, "image", "inspect", tag], "Could not recheck image ID.")
                )
                require((info.get("Id") or info["ID"]) == expected, "Image changed during cleanup.")
                command(
                    [*engine, "image", "rm", "--no-prune", tag],
                    f"Could not remove {tag}. Check for other users and rerun preview.",
                )
                report["changed"] = True


def project_action(args, report, runtime):
    from agent_stack import nemoclaw
    from agent_stack.config import load, read_yaml

    native = ROOT / args.config
    toolkit = ROOT / args.toolkit
    require(native.parent == toolkit.parent == ROOT, "Keep both YAML files in the checkout root.")
    cfg = load(regular_path(native), regular_path(toolkit))
    out = regular_path(runtime / cfg.project)
    uid = read_uid(out) if regular_path(out / "uid").exists() else None
    supplied = uuid.UUID(cfg.document["metadata"]["uid"])
    require(
        not uid or not supplied.int or str(supplied) == uid,
        "Agent Config UID conflicts with local state. Restore the original configuration.",
    )
    engine = nemoclaw.engine(cfg)
    applied = regular_path(out / "applied.json").exists()
    stopped = regular_path(out / "stopped").exists()
    record = regular_path(out / "build.json")
    report.update(
        project=cfg.project,
        uid=uid,
        engine=engine[0],
        socket=engine[-1],
        applied=applied,
        stopped=stopped,
        build_record=record.is_file(),
    )
    if args.action in ("destroy", "remove-images") and args.apply:
        require(uid and args.confirm == uid, "Supply --confirm with the verified deployment UID.")
    if args.action == "remove-images":
        require(record.is_file() and uid, "Missing build record or UID. Inspect images manually.")
        build = json.loads(record.read_text())
        require(
            build["engine"] == engine[0] and build["socket"] == engine[-1],
            "Use the original build engine and socket.",
        )
        remove_images(args, report, out, engine, build)
        return
    state = regular_path(out / "state")
    report["state"] = str(state) if state.exists() else None
    if not applied and state.exists():
        report["notes"].append("Retained state found. Check the native destruction plan.")
    if applied:
        info = json.loads((out / "applied.json").read_text())
        require(
            uid
            and info["socket"] == engine[-1]
            and info["engine"] == engine[0]
            and info["sandbox"] == cfg.hermes.sandbox_name,
            "Restore the applied settings.",
        )
    if args.action == "destroy" and applied:
        require(not stopped, "Resume the matching deployment before destroying it.")
        require(state.is_dir(), "Missing native deployment state.")
        deployed = read_yaml(regular_path(out / "deployment.yaml"))
        require(
            deployed["metadata"]["uid"] == uid and deployed["metadata"]["name"] == cfg.project,
            "Deployment identity mismatch.",
        )
        report["notes"].append(
            "WARNING: Destruction will discard sandbox data without a new backup."
            if args.skip_backup
            else "Requires idle workload and verified export before destruction."
        )
    cid = viewer(engine, cfg.project)
    report["viewer"] = cid
    if args.action == "inventory":
        if uid:
            report["labeled_resources"] = labeled_resources(engine, uid)
        if record.is_file():
            build = json.loads(record.read_text())
            if build["engine"] == engine[0] and build["socket"] == engine[-1]:
                report["recorded_images"] = {
                    k: build["images"][k] for k in ("agent", "gym", "verifier")
                }
            else:
                report["notes"].append("Build engine differs from the selected engine.")
        report["notes"].append(
            "Preview one action with --stop, --destroy, --remove-images or --uninstall-nemoclaw."
        )
        return
    if args.action == "destroy" and not applied:
        with ExitStack() as locks:
            check_retired(out, "nemoclaw", args.apply, report["notes"], locks)
        report["notes"].append("No applied workload recorded. Use --stop for a viewer.")
        return
    if not args.apply:
        return
    cli = [ROOT / ".venv/bin/agent-stack", "--config", native, "--toolkit", toolkit]
    if args.action == "stop":
        if cid or (applied and not stopped):
            command([*cli, "down"], "Stop failed. Check native status and viewer before retrying.")
            report["changed"] = True
    else:
        destroy = [*cli, "destroy", "--confirm", uid]
        if args.skip_backup:
            destroy.append("--skip-backup")
        output = command(
            destroy,
            "Destroy failed. Preserve state and backups. Check native recovery.",
        )
        report["changed"] = True
        for line in output.splitlines():
            if line.startswith("Verified private sandbox export: "):
                report["backup"] = line.split(": ", 1)[1]
        if cid:
            command([*engine, "stop", cid], "Workload removed. Retry viewer cleanup with --stop.")


def main():
    parser = argparse.ArgumentParser(
        prog="bash scripts/cleanup.sh", description=__doc__, allow_abbrev=False
    )
    actions = parser.add_mutually_exclusive_group()
    for name, help_text in [
        ("list-nemoclaw", "list the pinned version and local bundle directories without an engine"),
        ("stop", "pause the viewer and idle sandbox"),
        (
            "destroy",
            "retire a running idle workload and stop its viewer (verified export by default)",
        ),
        ("remove-images", "remove only the last verified local build tags after teardown"),
        ("uninstall-nemoclaw", "remove only the verified per-user bundle after all deployments"),
    ]:
        actions.add_argument(
            "--" + name, action="store_const", dest="action", const=name, help=help_text
        )
    parser.set_defaults(action="inventory")
    parser.add_argument("--apply", action="store_true", help="execute one action (default preview)")
    parser.add_argument("--confirm", help="exact deployment UID or bundle tag " + TAG)
    parser.add_argument(
        "--skip-backup",
        action="store_true",
        help="with --destroy only, discard disposable sandbox data without a verified export",
    )
    parser.add_argument(
        "--confirm-unshared",
        action="store_true",
        help="confirm no other checkout needs this NemoClaw bundle",
    )
    parser.add_argument("--config", default="nemoclaw.yaml")
    parser.add_argument("--toolkit", default="toolkit.yaml")
    parser.add_argument("--json", action="store_true", help="print one JSON result")
    args = parser.parse_args()
    if args.skip_backup and args.action != "destroy":
        parser.error("--skip-backup requires --destroy")
    runtime = ROOT / ".runtime/nemoclaw"
    dest = Path.home() / ".local/opt/nemoclaw" / TAG
    report = dict(action=args.action, apply=args.apply, changed=False, notes=[])
    if args.action == "destroy":
        report["skip_backup"] = args.skip_backup
    try:
        require(RELEASE.fullmatch(TAG), "Expected an exact release number in nemoclaw.version.")
        require(
            not args.apply or args.action not in ("inventory", "list-nemoclaw"),
            "Choose a cleanup action with --apply.",
        )
        require(not args.apply or os.geteuid() != 0, "Run as the deployment user without sudo.")
        require(
            not args.confirm_unshared or args.action == "uninstall-nemoclaw",
            "--confirm-unshared only applies to bundle removal.",
        )
        if args.action in ("inventory", "list-nemoclaw", "uninstall-nemoclaw"):
            regular_path(dest.parent)
            report.update(
                pinned_version=TAG,
                bundle_root=str(dest.parent),
                bundle_versions=list_bundles(dest.parent),
            )
        if args.action != "list-nemoclaw":
            regular_path(runtime)
        if args.action in ("inventory", "uninstall-nemoclaw"):
            regular_path(dest)
            report.update(bundle=str(dest), installed=dest.is_dir())
            report["local_projects"] = (
                sorted(p.name for p in runtime.iterdir() if p.is_dir()) if runtime.exists() else []
            )
        if args.action == "uninstall-nemoclaw":
            uninstall(args, report, runtime, dest)
        elif args.action != "list-nemoclaw":
            report["notes"].append(
                "Keep settings, credentials, backups, reports and native state. "
                "Inspect retained storage separately. See docs/cleanup.md."
            )
            if args.action == "inventory" and not (ROOT / args.config).exists():
                report["notes"].append("No selected Agent Config. No engine inspected.")
            else:
                project_action(args, report, runtime)
        report["exit_code"] = 0
    except Blocked as exc:
        report.update(exit_code=1, error=str(exc))
    except (
        OSError,
        ValueError,
        KeyError,
        IndexError,
        TypeError,
        AttributeError,
        RuntimeError,
        ImportError,
        subprocess.SubprocessError,
    ):
        report.update(
            exit_code=1,
            error="Cannot verify files, tools or engine. Check setup, "
            "original configuration and state. See docs/cleanup.md.",
        )
    if args.json:
        print(json.dumps(report))
    else:
        print("Apply" if args.apply else "Preview (no changes)")
        for key, value in report.items():
            if key not in ("notes", "apply", "exit_code"):
                print(f"{key}: {value}")
        for note in report["notes"]:
            print(note)
    return report["exit_code"]


if __name__ == "__main__":
    sys.exit(main())
