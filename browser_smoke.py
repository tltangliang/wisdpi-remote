"""Test the packaged host and actual viewer in Chromium on a CI runner."""
import subprocess
import sys
from playwright.sync_api import sync_playwright

host = subprocess.Popen(["dist/WisdPiRemote/WisdPiRemote",*sys.argv[1:]],
                        stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
try:
    url = host.stdout.readline().strip().split()[-1]
    assert ":8765/#" in url
    if "--lan" in sys.argv:
        assert "127.0.0.1" not in url
    with sync_playwright() as p:
        browser = p.chromium.launch(channel="chrome")
        page = browser.new_page()
        page.on("pageerror", lambda e: print(e))
        page.goto(url)
        if "--lan" in sys.argv:
            assert not page.evaluate("window.isSecureContext")
        page.wait_for_selector("#code:not(:empty)")
        host.stdin.write(page.locator("#code").inner_text()+"\n")
        host.stdin.flush()
        page.wait_for_function("document.querySelector('video').currentTime > 0")
        assert "仅查看" in page.locator("#status").inner_text()
        if "--demo" not in sys.argv:
            assert "演示" not in page.locator("#status").inner_text()
            assert page.evaluate("document.querySelector('video').videoWidth") > 0
        page.click("#stop")
        assert host.wait(timeout=15)==0
        browser.close()
        print("PASS: packaged demo, Chromium playback, disconnect")
finally:
    if host.poll() is None:
        host.kill()
        host.wait()
