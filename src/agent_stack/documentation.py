"""Build the public guides in isolation from local deployments and reports."""

import re
import shutil
import subprocess
import sys
import tempfile
import tomllib
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from agent_stack.report_storage import locked

REPO = "https://github.com/filippo82/nvidia-agent-toolkit-101"
ASSETS = (
    "guide.css",
    "inter.woff2",
    "inter-license.txt",
    "roboto-mono.ttf",
    "roboto-mono-license.txt",
    "viewer.js",
    "stack.svg",
    "remote.svg",
    "lifecycle.svg",
    "evaluation.svg",
    "overview.png",
    "attempts.png",
)


def pages(nav):
    for entry in nav:
        for value in entry.values():
            if isinstance(value, str):
                yield value
            else:
                yield from pages(value)


def site_markdown(text):
    """Keep GitHub-relative source links in Markdown without serving the checkout."""

    def source(match):
        path = match[1]
        kind = "tree" if path in {"docker", "scripts", "web"} else "blob"
        return f"]({REPO}/{kind}/main/{path})"

    return re.sub(r"\]\(\.\./([\w./-]+)\)", source, text)


def build(root: Path) -> Path:
    root = root.resolve()
    runtime = root / ".runtime"
    runtime.mkdir(exist_ok=True, mode=0o700)
    dest = root / "web/docs"
    with locked(runtime / "docs.lock"), tempfile.TemporaryDirectory(dir=runtime) as tmp:
        work = Path(tmp)
        config = root / "zensical.toml"
        nav = tomllib.loads(config.read_text())["project"]["nav"]
        shutil.copyfile(config, work / config.name)
        source = root / "docs"
        staged = work / "docs"
        (staged / "assets").mkdir(parents=True)
        guides = list(pages(nav))
        if any(not re.fullmatch(r"[a-z0-9-]+\.md", name) for name in guides):
            raise ValueError("Only Markdown pages in docs/ can appear in navigation")
        for name in [
            *guides,
            *("assets/" + item for item in ASSETS),
            "overrides/partials/source.html",
        ]:
            path = source / name
            if not path.is_file() or path.resolve() != path:
                raise ValueError(f"Expected a regular documentation file at {path}")
            if name.startswith("overrides/"):
                (work / name).parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(path, work / name)
            elif path.suffix == ".md":
                (staged / name).write_text(site_markdown(path.read_text()))
            else:
                shutil.copyfile(path, staged / name)
        subprocess.run(
            [sys.executable, "-m", "zensical", "build", "--clean", "--strict"],
            cwd=work,
            check=True,
        )
        site = work / "site"
        if not (site / "index.html").is_file():
            raise RuntimeError("Documentation build produced no home page")
        # Replace only our own previous build. Keep the working site on build failures.
        marker = ".agent-stack-docs"
        (site / marker).touch()
        previous = work / "previous"
        if dest.exists():
            if dest.is_symlink() or not (dest / marker).is_file():
                raise ValueError(f"Refusing to overwrite an unmanaged directory at {dest}")
            dest.rename(previous)
        try:
            site.rename(dest)
        except OSError:
            if previous.exists():
                previous.rename(dest)
            raise
    return dest


class GuideHandler(SimpleHTTPRequestHandler):
    def list_directory(self, path):
        self.send_error(404)

    def send_head(self):
        path = Path(self.translate_path(self.path))
        if path.is_dir():
            path = path / "index.html"
        if not path.resolve().is_relative_to(Path(self.directory).resolve()):
            self.send_error(404)
            return None
        return super().send_head()


def preview(site, port):
    if not 1 <= port <= 65535:
        raise ValueError("Choose a port from 1 to 65535")
    handler = partial(GuideHandler, directory=site)
    with ThreadingHTTPServer(("127.0.0.1", port), handler) as server:
        print(f"Documentation: http://127.0.0.1:{port}/ (Ctrl+C to stop)", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
