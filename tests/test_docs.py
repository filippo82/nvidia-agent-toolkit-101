"""Documentation contracts must fail clearly without executing example commands."""

import importlib.util
from pathlib import Path

import pytest

from agent_stack import cli, config

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("check_docs", ROOT / "scripts/check_docs.py")
docs = importlib.util.module_from_spec(spec)
spec.loader.exec_module(docs)


def test_repository_documentation():
    assert docs.check(ROOT) == []


def test_relative_reference_and_encoded_links_and_duplicate_anchors(tmp_path):
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs/a guide.md").write_text("# Café / API\n## Repeat\n## Repeat\n")
    (tmp_path / "README.md").write_text(
        "[guide](<docs/a guide.md#café--api>)\n"
        "[repeat][r]\n[r]: docs/a%20guide.md#repeat-1\n"
        "```md\n[not a link](missing.md)\n```\n"
        "Inline `[also not a link](missing.md)`\n"
        "[external](https://example.invalid/unavailable#absent)\n"
    )
    assert docs.check(tmp_path) == []


@pytest.mark.parametrize(
    "link,expected",
    [
        ("[x](missing.md)", "missing linked file"),
        ("[x](README.md#missing)", "missing heading anchor"),
        ("[x](../outside.md)", "link escapes repository"),
        ("[x][missing]", "undefined link reference"),
    ],
)
def test_broken_link_has_file_and_line(tmp_path, link, expected):
    (tmp_path / "README.md").write_text("# Example\n" + link + "\n")
    errors = docs.check(tmp_path)
    assert len(errors) == 1
    assert errors[0].startswith("README.md:2:")
    assert expected in errors[0]


def test_valid_cli_examples_do_not_load_config_or_run_subprocesses(tmp_path, monkeypatch):
    def forbidden(*_args, **_kwargs):
        raise AssertionError("documentation check executed a command")

    monkeypatch.setattr(cli, "load", forbidden)
    monkeypatch.setattr(config, "render", forbidden)
    monkeypatch.setattr(cli.subprocess, "run", forbidden)
    (tmp_path / "README.md").write_text(
        "```sh\nuv run agent-stack up --web\n"
        "uv run agent-stack eval --suite coding-data \\\n"
        "  --split pilot --repeats 1 --case-delay 60\n"
        "uv run agent-stack --config nemoclaw.yaml --toolkit toolkit.yaml configure\n"
        "uv run agent-stack migrate --from config.local.yaml\n"
        "uv run agent-stack report artifacts/RUN_ID\n"
        "uv run agent-stack --help\n```\n"
        "```text\nuv run agent-stack imaginary\n```\n"
    )
    assert docs.check(tmp_path) == []


@pytest.mark.parametrize(
    "command",
    [
        "eval --unknown",
        "eval --suite absent",
        "eval --case-delay 61",
        "eval --repeats 0",
        "eval --smoke --suite coding-data",
        "configure --config nemoclaw.yaml",
        "up && uv run agent-stack down",
        "report 'unfinished",
    ],
)
def test_invalid_cli_example_fails(tmp_path, command):
    (tmp_path / "README.md").write_text("```sh\nuv run agent-stack " + command + "\n```\n")
    errors = docs.check(tmp_path)
    assert len(errors) == 1
    assert errors[0].startswith("README.md:2: invalid CLI example:")


def test_unfinished_continuation_fails_at_its_start(tmp_path):
    (tmp_path / "README.md").write_text("```sh\nuv run agent-stack eval \\\n```\n")
    assert docs.check(tmp_path) == ["README.md:2: unfinished CLI continuation"]
