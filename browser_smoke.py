"""Test the packaged host and actual viewer in Chromium on a CI runner."""
import subprocess
from playwright.sync_api import sync_playwright

host = subprocess.Popen(["dist/WisdPiRemote/WisdPiRemote","--demo"],
                        stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
try:
    url = host.stdout.readline().strip().split()[-1]
    assert url.startswith("http://127.0.0.1:8765/#")
    with sync_playwright() as p:
        browser = p.chromium.launch(channel="chrome")
        page = browser.new_page()
        page.on("pageerror", lambda e: print(e))
        page.goto(url)
        page.wait_for_selector("#code:not(:empty)")
        host.stdin.write(page.locator("#code").inner_text()+"\n")
        host.stdin.flush()
        page.wait_for_function("document.querySelector('video').currentTime > 0")
        assert "仅查看" in page.locator("#status").inner_text()
        page.click("#stop")
        assert host.wait(timeout=15)==0
        browser.close()
        print("PASS: packaged demo, Chromium playback, disconnect")
finally:
    if host.poll() is None:
        host.kill()
        host.wait()
