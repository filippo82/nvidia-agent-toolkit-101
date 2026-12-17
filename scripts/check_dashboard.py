"""Run offline dashboard regressions in headless Chrome, with no model/network calls."""

import argparse
import base64
import json
import os
import selectors
import shutil
import subprocess
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class ChromePipe:
    """Use Chrome's local debugging pipe to set an exact mobile viewport."""

    def __init__(self, browser, profile):
        self.stderr = tempfile.TemporaryFile()
        self.process = subprocess.Popen(
            [
                "/bin/sh",
                "-c",
                'exec "$@" 3<&0 4>&1',
                "chrome-pipe",
                browser,
                "--headless",
                "--disable-gpu",
                "--no-first-run",
                "--no-default-browser-check",
                "--disable-background-networking",
                "--remote-debugging-pipe",
                f"--user-data-dir={profile}",
            ],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=self.stderr,
        )
        self.selector = selectors.DefaultSelector()
        self.selector.register(self.process.stdout, selectors.EVENT_READ)
        self.buffer = b""
        self.sequence = 0

    def call(self, method, params=None, session=None):
        self.sequence += 1
        message = {"id": self.sequence, "method": method, "params": params or {}}
        if session:
            message["sessionId"] = session
        self.process.stdin.write(json.dumps(message).encode() + b"\0")
        self.process.stdin.flush()
        deadline = time.monotonic() + 20
        while time.monotonic() < deadline:
            while b"\0" in self.buffer:
                frame, self.buffer = self.buffer.split(b"\0", 1)
                reply = json.loads(frame)
                if reply.get("id") == self.sequence:
                    if "error" in reply:
                        raise RuntimeError(reply["error"])
                    return reply.get("result", {})
            if self.selector.select(timeout=0.2):
                chunk = os.read(self.process.stdout.fileno(), 65536)
                if not chunk:
                    raise RuntimeError("Chrome debugging pipe closed")
                self.buffer += chunk
        raise TimeoutError(f"Chrome did not reply to {method}")

    def close(self):
        # Let Chrome finish writing its profile before TemporaryDirectory cleanup.
        try:
            self.call("Browser.close")
        except (OSError, RuntimeError):
            if self.process.poll() is None:
                self.process.terminate()
        try:
            self.process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            self.process.kill()
            self.process.wait(timeout=5)
        self.selector.close()
        self.process.stdin.close()
        self.process.stdout.close()
        self.stderr.close()


def check(browser, width, screenshot=None, saved_report=None):
    page = (ROOT / "web/index.html").read_text()
    sample = json.loads((ROOT / "web/sample/report.json").read_text())
    fixture = "const sampleFixture = " + json.dumps(sample) + ";\n"
    fixture += (ROOT / "tests/fixtures/dashboard-check.js").read_text()
    page = page.replace(
        '<link rel="stylesheet" href="style.css">',
        "<style>" + (ROOT / "web/style.css").read_text() + "</style>",
    )
    page = page.replace(
        '<script src="app.js"></script>',
        "<script>"
        + fixture
        + "</script><script>"
        + (ROOT / "web/app.js").read_text()
        + "</script>",
    )
    page = page.replace(
        '<script src="live.js"></script>',
        "<script>"
        + (ROOT / "web/live.js").read_text()
        + "</script><script>"
        + (ROOT / "tests/fixtures/dashboard-assert.js").read_text()
        + "</script>",
    )
    if saved_report:
        # Escape script-closing characters in task text from private local artifacts.
        data = json.dumps(json.loads(saved_report.read_text())).replace("<", "\\u003c")
        snapshot_check = """
        (async () => {
          try {
            await new Promise(resolve => nativeTimer(resolve, 50));
            const saved = validateReport(SAVED_DATA);
            renderReport(saved, "reports/saved/report.json");
            latestReport = saved;
            $("runs").replaceChildren(node("option", saved.run_id));
            statusText();
            if (browserErrors.length) throw Error(browserErrors.join(", "));
            if (document.documentElement.scrollWidth > window.innerWidth) {
              throw Error("Page overflow");
            }
            window.scrollTo(0, 0);
            await new Promise(resolve => nativeTimer(resolve, 50));
            document.body.dataset.qa = "passed";
            document.body.dataset.checks = "saved-report,render,responsive";
          } catch (error) {
            document.body.dataset.qa = "failed";
            document.body.dataset.error = error.stack;
          }
        })();
        """.replace("SAVED_DATA", data)
        start = page.rindex("<script>")
        page = page[:start] + "<script>" + snapshot_check + "</script></body></html>"
    with tempfile.TemporaryDirectory(prefix="agent-dashboard-") as directory:
        root = Path(directory)
        path = root / "check.html"
        path.write_text(page)
        chrome = ChromePipe(browser, root / "profile")
        try:
            target = chrome.call("Target.createTarget", {"url": "about:blank"})["targetId"]
            session = chrome.call("Target.attachToTarget", {"targetId": target, "flatten": True})[
                "sessionId"
            ]
            chrome.call(
                "Emulation.setDeviceMetricsOverride",
                {
                    "width": width,
                    "height": 1000,
                    "deviceScaleFactor": 1,
                    "mobile": False,
                },
                session,
            )
            chrome.call("Page.navigate", {"url": path.as_uri()}, session)
            deadline = time.monotonic() + 25
            body = {}
            expression = "JSON.stringify({...document.body?.dataset,width:innerWidth})"
            while time.monotonic() < deadline:
                result = chrome.call(
                    "Runtime.evaluate",
                    {
                        "expression": expression,
                        "returnByValue": True,
                    },
                    session,
                )
                body = json.loads(result.get("result", {}).get("value", "{}"))
                if body.get("qa") in {"passed", "failed"}:
                    break
                time.sleep(0.02)
            if body.get("qa") != "passed" or body.get("width") != width:
                raise SystemExit(f"Dashboard {width}px failed: {body}")
            if screenshot:
                data = chrome.call("Page.captureScreenshot", {"format": "png"}, session)["data"]
                screenshot.write_bytes(base64.b64decode(data))
            print(f"Dashboard {width}px passed: {body['checks']}")
        finally:
            chrome.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--browser",
        default=shutil.which("google-chrome")
        or "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
    )
    parser.add_argument("--screenshot-dir", type=Path)
    parser.add_argument(
        "--report", type=Path, help="Render a saved report instead of regression fixtures"
    )
    args = parser.parse_args()
    if args.screenshot_dir:
        args.screenshot_dir.mkdir(parents=True, exist_ok=True)
    for width in (1440, 390):
        screenshot = (
            (args.screenshot_dir / f"dashboard-{width}.png").resolve()
            if args.screenshot_dir
            else None
        )
        check(args.browser, width, screenshot, args.report)


if __name__ == "__main__":
    main()
