"""Check the real web bundle against two loopback services. Only offline fixture traffic."""

import argparse
import os
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from urllib.request import urlopen


def wait(url):
    for _ in range(120):
        try:
            with urlopen(url, timeout=0.3) as response:
                if response.status == 200:
                    return
        except OSError:
            time.sleep(0.15)
    raise RuntimeError("local service unavailable")


def main():
    from playwright.sync_api import sync_playwright

    cli = argparse.ArgumentParser()
    cli.add_argument("--snapshots", type=Path)
    cli.add_argument("--browser")
    cli.add_argument("--python", default=sys.executable)
    args = cli.parse_args()
    base = "http://127.0.0.1:5173"
    if args.snapshots:
        args.snapshots.mkdir(exist_ok=True, parents=True)
    for port in (5173, 8000, 8011):
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", port))
    if not Path("web/dist/index.html").exists():
        raise SystemExit("Build web first")
    with tempfile.TemporaryDirectory() as tmp:
        env = {k: v for k, v in os.environ.items() if not k.startswith(("RC_", "DEMO_"))}
        env.update(
            DEMO_DATABASE=str(Path(tmp) / "test.sqlite"),
            DEMO_MODE="offline",
            DEMO_ORIGIN=base,
            DETECTOR_URL="http://127.0.0.1:8011",
        )
        key = subprocess.check_output(
            [args.python, "-m", "reply_canary.lab.access", "create-key"], env=env, text=True
        ).strip()
        tasks = []
        try:
            for entry, port in (
                ("reply_canary.judge_api:app", 8011),
                ("reply_canary.lab.api:app", 8000),
            ):
                tasks.append(
                    subprocess.Popen(
                        [
                            args.python,
                            "-m",
                            "uvicorn",
                            entry,
                            "--port",
                            str(port),
                            "--host",
                            "127.0.0.1",
                            "--no-access-log",
                        ],
                        env=env,
                    )
                )
            wait("http://127.0.0.1:8000/api/health")
            tasks.append(
                subprocess.Popen(
                    [
                        "node",
                        "node_modules/vite/bin/vite.js",
                        "preview",
                        "--strictPort",
                        "--port",
                        "5173",
                        "--host",
                        "127.0.0.1",
                    ],
                    cwd="web",
                    env=env,
                )
            )
            wait(base + "/api/health")
            with sync_playwright() as pw:
                browser = pw.chromium.launch(headless=True, executable_path=args.browser)
                ctx = browser.new_context(
                    viewport={"width": 1440, "height": 975}, device_scale_factor=2
                )
                page = ctx.new_page()
                page.set_default_timeout(12000)
                failures = []
                remote = []
                page.on("pageerror", lambda e: failures.append(type(e).__name__))
                page.on(
                    "request",
                    lambda req: (
                        remote.append("unexpected request")
                        if not req.url.startswith(base + "/") or key[7:] in req.url
                        else None
                    ),
                )

                def capture(name):
                    page.evaluate("document.fonts.ready")
                    page.wait_for_timeout(170)
                    extras = page.evaluate(
                        "Array.from(document.querySelectorAll('body *')).filter(e=>e.getBoundingClientRect().right>innerWidth+1).map(e=>e.className).slice(0,7)"
                    )
                    assert page.evaluate(
                        "document.documentElement.scrollWidth <= window.innerWidth + 1"
                    ), (name, extras)
                    if args.snapshots:
                        page.screenshot(
                            path=args.snapshots / (name + ".png"),
                            full_page=True,
                            animations="disabled",
                        )

                page.goto(base)
                page.locator("#access").wait_for()
                capture("welcome")
                page.locator(".tabs button").nth(1).click()
                for w in [390, 320]:
                    page.set_viewport_size({"width": w, "height": 850})
                    capture("welcome-" + str(w))
                page.set_viewport_size({"width": 1440, "height": 1000})
                page.goto(base + "/" + key)
                page.reload()
                page.locator(".settings").wait_for()
                assert "key=" not in page.url
                page.locator(".settings .primary").click()
                page.locator(".revealed").wait_for()
                assert "changed" in page.locator(".evidence h2").inner_text().lower()
                page.locator(".rows button").first.click()
                page.locator("dialog[open]").wait_for()
                assert len(page.locator("dialog pre").all()) >= 2
                page.keyboard.press("Escape")
                capture("simulation")
                page.get_by_role("button", name="RU", exact=True).click()
                page.get_by_role("button", name="Сменить тему").click()
                page.set_viewport_size({"width": 393, "height": 852})
                capture("simulation-mobile")
                page.locator(".choices button").first.click()
                page.locator(".settings .primary").click()
                page.locator(".revealed").wait_for()
                assert "60 / 60" in page.locator(".pairs .cap").inner_text()
                page.locator(".choices button").nth(2).click()
                page.locator(".settings .examples button").first.click()
                assert page.locator("textarea").input_value()
                page.locator(".settings .primary").click()
                page.locator(".revealed").wait_for()
                capture("system-mobile")
                assert not failures and not remote
                browser.close()
                print(
                    "Verified control, intervention, custom prompt, reveal, no external traffic, English/Russian, mobile and dark mode."
                )
        finally:
            for task in reversed(tasks):
                task.terminate()
                task.wait(8)


if __name__ == "__main__":
    main()
