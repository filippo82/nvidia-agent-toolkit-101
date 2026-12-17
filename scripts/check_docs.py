"""Check repository Markdown links and CLI examples, without running the examples."""

from __future__ import annotations

import argparse
import contextlib
import html
import io
import re
import shlex
import sys
import unicodedata
from pathlib import Path
from unittest.mock import patch
from urllib.parse import unquote, urlsplit

FENCE = re.compile(r"^\s{0,3}(`{3,}|~{3,})(.*)$")
LINK = re.compile(
    r"!?\[[^\]\n]*\]\(\s*(<[^>\n]+>|(?:\\.|[^()\s]|\([^()\n]*\))+?)"
    r"(?:\s+[\"'][^\n]*[\"'])?\s*\)"
)
REFERENCE = re.compile(r"^\s{0,3}\[([^\]]+)\]:\s*(<[^>]+>|\S+)")
CLI = re.compile(r"^(?:\$\s+)?uv\s+run\s+agent-stack(?:\s|$)")


def lines(text):
    """Yield line number, contents, and fence language (None outside a fence)."""
    fence, language = None, None
    for number, line in enumerate(text.splitlines(), 1):
        marker = FENCE.match(line)
        if fence:
            if marker and marker[1][0] == fence[0] and len(marker[1]) >= len(fence):
                if not marker[2].strip():
                    fence, language = None, None
                    continue
        elif marker:
            fence, language = marker[1], marker[2].strip().lower()
            continue
        yield number, line, language


def anchors(text):
    """Heading IDs for the ATX headings used in these GitHub-rendered guides."""
    result = set()
    for _, line, language in lines(text):
        if language is not None:
            continue
        heading = re.match(r"^\s{0,3}#{1,6}\s+(.+?)(?:\s+#+\s*)?$", line)
        if not heading:
            continue
        title = html.unescape(re.sub(r"<[^>]*>", "", heading[1])).lower()
        slug = "".join(
            c
            for c in title
            if c in {"-", "_", " "} or unicodedata.category(c)[0] in {"L", "N", "M"}
        ).replace(" ", "-")
        candidate, suffix = slug, 0
        while candidate in result:
            suffix += 1
            candidate = f"{slug}-{suffix}"
        result.add(candidate)
    return result


def cli_parser():
    """Capture the real parser before main can load config or invoke subprocesses."""
    from agent_stack import cli

    class Captured(Exception):
        pass

    parser = None

    def capture(instance, *_args, **_kwargs):
        nonlocal parser
        parser = instance
        raise Captured

    with patch.object(argparse.ArgumentParser, "parse_args", capture):
        try:
            cli.main()
        except Captured:
            pass
    if parser is None:
        raise RuntimeError("Could not capture agent-stack argument parser")
    return parser


def cli_error(command, parser):
    try:
        lexer = shlex.shlex(command, posix=True, punctuation_chars=";&|<>")
        lexer.whitespace_split = True
        words = list(lexer)
        if words and words[0] == "$":
            words = words[1:]
        if any(word and set(word) <= set(";&|<>") for word in words):
            return "use a standalone agent-stack example without shell operators"
    except ValueError as error:
        return str(error)
    output = io.StringIO()
    with contextlib.redirect_stdout(output), contextlib.redirect_stderr(output):
        try:
            parser.parse_args(words[3:])
        except SystemExit as error:
            if error.code:
                return output.getvalue().strip().splitlines()[-1]
    return None


def check(root: Path):
    root = root.resolve()
    files = sorted(
        {
            *root.glob("*.md"),
            *(root / "docs").rglob("*.md"),
            *(root / "tests/fixtures").rglob("*.md"),
        }
    )
    errors = []
    parser = cli_parser()
    headings = {}

    def report(source, number, message):
        errors.append(f"{source.relative_to(root)}:{number}: {message}")

    def check_link(source, number, target):
        target = html.unescape(target.strip("<>"))
        url = urlsplit(target)
        if url.scheme or url.netloc:
            return  # External references are reviewed manually, not fetched in CI.
        path = unquote(url.path)
        destination = (
            (root / path.lstrip("/") if path.startswith("/") else source.parent / path).resolve()
            if path
            else source
        )
        if not destination.is_relative_to(root):
            report(source, number, f"link escapes repository: {target}")
        elif not destination.exists():
            report(source, number, f"missing linked file: {target}")
        elif url.fragment and destination.suffix.lower() == ".md":
            if destination not in headings:
                headings[destination] = anchors(destination.read_text(encoding="utf-8"))
            if unquote(url.fragment) not in headings[destination]:
                report(source, number, f"missing heading anchor: {target}")

    for source in files:
        rows = list(lines(source.read_text(encoding="utf-8")))
        definitions = {}
        for number, line, language in rows:
            if language is None and (definition := REFERENCE.match(line)):
                key = " ".join(definition[1].lower().split())
                definitions[key] = definition[2]
                check_link(source, number, definition[2])
        pending, start = "", 0
        for number, line, language in rows:
            if language is None:
                # Inline code is documentation text, not a Markdown link.
                prose = re.sub(r"(`+).*?\1", "", line)
                for link in LINK.finditer(prose):
                    check_link(source, number, link[1])
                for reference in re.finditer(r"\[([^\]]+)\]\[([^\]]*)\]", prose):
                    key = " ".join((reference[2] or reference[1]).lower().split())
                    if key not in definitions:
                        report(source, number, f"undefined link reference: {key}")
            if language in {"sh", "shell", "bash", "console"}:
                command = line.strip()
                if not pending and not CLI.match(command):
                    continue
                if not pending:
                    start = number
                pending += command
                if pending.endswith("\\"):
                    pending = pending[:-1] + " "
                    continue
                if error := cli_error(pending, parser):
                    report(source, start, f"invalid CLI example: {error}")
                pending = ""
            elif pending:
                report(source, start, "unfinished CLI continuation")
                pending = ""
        if pending:
            report(source, start, "unfinished CLI continuation")
    return errors


def main():
    root = Path(__file__).resolve().parents[1]
    errors = check(root)
    if errors:
        print("\n".join(errors), file=sys.stderr)
        return 1
    print("Documentation links and agent-stack CLI examples passed (offline; examples not run).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
