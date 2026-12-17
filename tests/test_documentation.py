"""The guides must work in a fresh checkout, at either URL prefix."""

import shutil
import sys
import tomllib
from html import unescape
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import unquote, urlsplit

import pytest

from agent_stack import cli, documentation, nemoclaw

ROOT = Path(__file__).resolve().parents[1]


class Links(HTMLParser):
    def __init__(self, page):
        super().__init__()
        self.ids = set()
        self.targets = []
        self.feed(page.read_text())

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if "id" in attrs:
            self.ids.add(attrs["id"])
        for name in ("href", "src"):
            if name in attrs:
                target = urlsplit(attrs[name])
                if target.scheme or target.netloc:
                    assert tag == "a", f"External asset: {target}"
                else:
                    self.targets.append(target)


@pytest.fixture
def checkout(tmp_path):
    shutil.copytree(ROOT / "docs", tmp_path / "docs")
    shutil.copyfile(ROOT / "zensical.toml", tmp_path / "zensical.toml")
    (tmp_path / "web").mkdir()
    return tmp_path


def test_build_and_crawl_without_configuration(checkout, monkeypatch):
    project = tomllib.loads((checkout / "zensical.toml").read_text())["project"]
    registered = sorted(documentation.pages(project["nav"]))
    assert registered == sorted(p.name for p in (ROOT / "docs").glob("*.md"))
    (checkout / "docs/private.md").write_text("do-not-index-this-file")
    (checkout / "docs/assets/backup.txt").write_text("do-not-index-this-file")
    monkeypatch.chdir(checkout)
    monkeypatch.setattr(sys, "argv", ["agent-stack", "docs", "--build-only"])
    cli.main()
    site = checkout / "web/docs"
    assert not (checkout / "nemoclaw.yaml").exists()
    assert not (site / "assets/backup.txt").exists()
    for font in ("inter.woff2", "roboto-mono.ttf"):
        assert (site / "assets" / font).is_file()
        assert (site / "assets" / f"{Path(font).stem}-license.txt").is_file()
        assert font in (site / "assets/guide.css").read_text()
    assert not (site / "private").exists()
    search = (site / "search.json").read_text()
    assert "tunnel" in search and "do-not-index-this-file" not in search
    pages = {p: Links(p) for p in site.rglob("index.html")}
    assert len(pages) == len(registered)
    for page, links in pages.items():
        for link in links.targets:
            assert not link.path.startswith("/"), (page, link)
            target = (page.parent / unquote(link.path)).resolve() if link.path else page
            if target.is_dir():
                target = target / "index.html"
            assert target.is_relative_to(site) and target.is_file(), (page, link)
            if link.fragment and target in pages:
                assert unquote(link.fragment) in pages[target].ids, (page, link)


@pytest.mark.parametrize("url", ["", "https://example.org/launch/project"])
def test_header_project_links(checkout, url):
    config = checkout / "zensical.toml"
    current = tomllib.loads(config.read_text())["project"]["extra"]["brev_launchable_url"]
    config.write_text(
        config.read_text().replace(
            f'brev_launchable_url = "{current}"', f'brev_launchable_url = "{url}"'
        )
    )
    site = documentation.build(checkout)
    for page in (site / "index.html", site / "install/index.html"):
        header = unescape(page.read_text().split("<header", 1)[1].split("</header>", 1)[0])
        assert f'href="{documentation.REPO}"' in header
        assert 'data-md-component="source"' not in header
        assert "Brev Launchable" in header
        assert ("Coming soon" in header) == (not url)
        if url:
            assert f'href="{url}"' in header


def test_bad_asset_preserves_last_build(checkout):
    site = checkout / "web/docs"
    site.mkdir()
    (site / ".agent-stack-docs").touch()
    (site / "index.html").write_text("previous")
    (checkout / ".env").write_text("fixture")
    image = checkout / "docs/assets/overview.png"
    image.unlink()
    image.symlink_to(checkout / ".env")
    with pytest.raises(ValueError, match="regular documentation file"):
        documentation.build(checkout)
    assert (site / "index.html").read_text() == "previous"


def test_preview_without_config(tmp_path, monkeypatch):
    target = tmp_path / "web/docs"
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(sys, "argv", ["agent-stack", "docs", "--port", "9091"])
    monkeypatch.setattr(documentation, "build", lambda root: root / "web/docs")
    previews = []
    monkeypatch.setattr(documentation, "preview", lambda *args: previews.append(args))
    cli.main()
    assert previews == [(target, 9091)]


@pytest.mark.parametrize("command", [["web"], ["up", "--web"], ["up"], ["status"]])
def test_viewer_commands_build_before_start(tmp_path, monkeypatch, command):
    for name in ("nemoclaw.yaml", "toolkit.yaml"):
        shutil.copyfile(ROOT / (name + ".example"), tmp_path / name)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(sys, "argv", ["agent-stack", *command])
    calls = []
    monkeypatch.setattr(documentation, "build", lambda root: calls.append("docs"))
    monkeypatch.setattr(nemoclaw, "start_web", lambda *_: calls.append("web"))
    monkeypatch.setattr(nemoclaw, "dispatch", lambda args, *_: calls.append(args.command))
    cli.main()
    expected = ["docs"] if "web" in command or "--web" in command else []
    assert calls == [*expected, command[0]]
