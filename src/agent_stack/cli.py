"""Deploy with NemoClaw Agent Configs, evaluate Hermes and inspect saved reports."""

from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

from agent_stack.config import load


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--config",
        type=Path,
        default=Path("nemoclaw.yaml"),
        help="native Agent Config (default: nemoclaw.yaml)",
    )
    parser.add_argument(
        "--toolkit", type=Path, help="defaults to toolkit.yaml alongside the Agent Config"
    )
    sub = parser.add_subparsers(dest="command", required=True)
    migrate = sub.add_parser("migrate", help="convert a legacy configuration offline")
    migrate.add_argument("--from", dest="source", required=True, type=Path)
    for command, help_text in {
        "doctor": "check the pinned bundle, container engine and provider settings",
        "configure": "validate settings and render configuration offline",
        "build": "build local agent, Gym and verifier images",
        "plan": "preview changes with NemoClaw",
        "status": "check sandbox, API and routing readiness",
        "connect": "start an interactive Hermes terminal",
        "web": "serve the local report viewer without starting inference",
    }.items():
        sub.add_parser(command, help=help_text)
    docs = sub.add_parser("docs", help="build and preview the guides without Docker or API keys")
    mode = docs.add_mutually_exclusive_group()
    mode.add_argument("--port", type=int, default=8091, help="loopback preview port (default 8091)")
    mode.add_argument("--build-only", action="store_true", help="generate web/docs and exit")
    destroy = sub.add_parser("destroy", help="export, verify and remove a managed workload")
    destroy.add_argument("--confirm", required=True, metavar="DEPLOYMENT_UID")
    up = sub.add_parser("up", help="start the deployment")
    up.add_argument("--web", action="store_true", help="also serve the static report viewer")
    sub.add_parser("down", help="stop local services and retain deployment state")
    evaluation = sub.add_parser("eval", help="run live inference and evaluation")
    evaluation_mode = evaluation.add_mutually_exclusive_group()
    evaluation_mode.add_argument("--smoke", action="store_true")
    evaluation_mode.add_argument("--suite", choices=["coding-data"])
    evaluation.add_argument("--split", choices=["pilot", "main"], default="main")
    evaluation.add_argument("--repeats", type=int, choices=range(1, 11))
    evaluation.add_argument("--case-delay", type=int, choices=range(0, 61), default=30)
    evaluation_mode.add_argument("--resume", type=Path)
    report = sub.add_parser("report", help="regenerate a report offline")
    report.add_argument("run", type=Path, help="evaluation artifact directory")
    args = parser.parse_args()
    root = args.config.resolve().parent
    try:
        if args.command == "docs":
            from agent_stack.documentation import build, preview

            site = build(root)
            print(f"Documentation built in {site}")
            if not args.build_only:
                preview(site, args.port)
            return
        if args.command == "report":
            from agent_stack.report import write_report

            path = write_report(args.run.resolve())
            print(f"Report: {path}")
            return
        from agent_stack import nemoclaw

        if args.command == "migrate":
            from agent_stack.migration import migrate

            return migrate(
                args.source, args.config, args.toolkit or args.config.with_name("toolkit.yaml")
            )
        config = load(args.config.resolve(), args.toolkit)
        if args.command == "web" or (args.command == "up" and args.web):
            from agent_stack.documentation import build

            build(root)
        if args.command == "web":
            return nemoclaw.start_web(config, root)
        nemoclaw.dispatch(args, config, root)
    except (ValueError, OSError, RuntimeError, subprocess.CalledProcessError) as exc:
        print(f"agent-stack: {exc}", file=sys.stderr)
        raise SystemExit(1) from None


if __name__ == "__main__":
    main()
