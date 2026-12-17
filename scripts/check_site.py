"""Exercise the static guides and capture annotated views of the bundled sample only."""

import argparse
import base64
import contextlib
import functools
import shutil
import tempfile
import threading
import time
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from check_dashboard import ROOT, ChromePipe


class QuietHandler(SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass


@contextlib.contextmanager
def serve(root):
    handler = functools.partial(QuietHandler, directory=root)
    with ThreadingHTTPServer(("127.0.0.1", 0), handler) as server:
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            yield f"http://127.0.0.1:{server.server_port}"
        finally:
            server.shutdown()
            thread.join()


class Browser:
    def __init__(self, chrome):
        self.chrome = chrome
        target = chrome.call("Target.createTarget", {"url": "about:blank"})["targetId"]
        self.session = chrome.call("Target.attachToTarget", {"targetId": target, "flatten": True})[
            "sessionId"
        ]

    def call(self, method, **kwargs):
        return self.chrome.call(method, kwargs, self.session)

    def js(self, expression):
        result = self.call("Runtime.evaluate", expression=expression, returnByValue=True)
        return result.get("result", {}).get("value")

    def wait(self, expression):
        until = time.monotonic() + 12
        while time.monotonic() < until:
            if self.js(f"Boolean({expression})"):
                return
            time.sleep(0.08)
        raise RuntimeError(f"{self.js('location.href')} did not satisfy {expression}")

    def window(self, width, height):
        self.call(
            "Emulation.setDeviceMetricsOverride",
            width=width,
            height=height,
            deviceScaleFactor=1,
            mobile=False,
        )

    def visit(self, url):
        self.call("Page.navigate", url=url)
        self.wait(f"location.href === '{url}' && document.readyState === 'complete'")

    def check(self, viewer, standalone):
        for width in (1440, 390):
            self.window(width, 900)
            for url in (standalone, viewer + "/docs"):
                if url == standalone:
                    self.visit(url + "/")
                    self.wait("!document.querySelector('.viewer-link')")
                else:
                    self.visit(viewer + "/")
                    self.wait("document.querySelector('#tasks details')")
                    self.wait(
                        "!document.querySelector('#update-status').innerText.includes('Could not')"
                    )
                    self.js("document.querySelector('.guide').click()")
                    self.wait(
                        f"location.href === '{url}/' && document.querySelector('.viewer-link')"
                    )
                self.wait("document.querySelector('article img')?.naturalWidth > 0")
                self.wait("document.documentElement.scrollWidth <= innerWidth")
                self.wait("document.readyState === 'complete'")
                self.js("document.querySelector('.md-search__button').click()")
                self.wait("document.activeElement.shadowRoot?.activeElement?.name === 'search'")
                self.call("Input.insertText", text="tunnel")
                result = "document.activeElement.shadowRoot?.querySelector('a[href*=remote]')"
                self.wait(result)
                self.js(result + ".click()")
                self.wait(
                    f"location.href.startsWith('{url}/remote/')"
                    " && document.readyState === 'complete'"
                )
                self.wait("document.querySelector('article img')?.naturalWidth > 0")
                self.wait("document.documentElement.scrollWidth <= innerWidth")
                self.wait("document.querySelector('article [data-clipboard-target]')")
                self.wait(
                    "performance.getEntriesByType('resource').every(r => "
                    "new URL(r.name).origin === location.origin || r.name.startsWith('data:'))"
                )
                if url != standalone:
                    self.js("document.querySelector('.viewer-link').click()")
                    self.wait(
                        f"location.href === '{viewer}/' && document.querySelector('#tasks details')"
                    )
            print(
                f"Guides {width}px passed on both paths, including search and dashboard navigation"
            )

    def capture(self, url):
        self.window(1340, 770)
        self.visit(url + "/")
        self.wait(
            "document.querySelector('#tasks details') && "
            "document.querySelector('#runs').value === 'sample/report.json'"
        )
        self.js("""
          window.markGuide = (selector, number) => {
            const box = document.querySelector(selector).getBoundingClientRect();
            const tag = document.createElement('div');
            tag.textContent = number;
            tag.style.cssText = 'position:absolute;z-index:100;background:#255736;color:white;'
              + 'border:3px solid #c2f58d;border-radius:50%;width:35px;height:35px;'
              + 'display:grid;place-items:center;font:bold 18px system-ui';
            tag.style.left = (box.left - 39) + 'px';
            tag.style.top = (scrollY + box.top + box.height / 2 - 17) + 'px';
            document.body.appendChild(tag);
          };
          markGuide('#runs',1); markGuide('#notice',2); markGuide('#cards',3);
        """)
        self.save("overview")
        self.window(1340, 850)
        self.js("""
          document.querySelector('#tasks details').open = true;
          document.querySelector('.task-comparison').scrollIntoView();
          markGuide('.task-controls',1);
          markGuide('#tasks summary',2);
        """)
        self.save("attempts")

    def save(self, name):
        time.sleep(0.25)
        data = self.call("Page.captureScreenshot", format="png")["data"]
        (ROOT / f"docs/assets/{name}.png").write_bytes(base64.b64decode(data))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--capture-sample", action="store_true")
    parser.add_argument(
        "--browser",
        default=shutil.which("google-chrome")
        or "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
    )
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp) / "web"
        (root / "sample").mkdir(parents=True)
        for name in ("index.html", "style.css", "app.js", "live.js", "sample/report.json"):
            shutil.copyfile(ROOT / "web" / name, root / name)
        chrome = ChromePipe(args.browser, Path(tmp) / "profile")
        try:
            browser = Browser(chrome)
            with serve(root) as viewer:
                if args.capture_sample:
                    browser.capture(viewer)
                else:
                    shutil.copytree(ROOT / "web/docs", root / "docs")
                    with serve(root / "docs") as standalone:
                        browser.check(viewer, standalone)
        finally:
            chrome.close()


if __name__ == "__main__":
    main()
