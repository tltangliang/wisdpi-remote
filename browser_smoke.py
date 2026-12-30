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
        view_only = "--demo" in sys.argv or "--view-only" in sys.argv
        assert ("仅查看" if view_only else "可控制") in page.locator("#status").inner_text()
        if "--demo" not in sys.argv:
            assert "演示" not in page.locator("#status").inner_text()
            assert page.evaluate("document.querySelector('video').videoWidth") > 0
        if not view_only:
            from Xlib.display import Display
            d = Display()
            root = d.screen().root
            before = root.query_pointer()
            page.wait_for_timeout(500)
            page.locator("video").hover(position={"x":420,"y":220})
            page.wait_for_timeout(500)
            after = root.query_pointer()
            assert (before.root_x,before.root_y) != (after.root_x,after.root_y)
            d.close()
            print("PASS: X11 mouse moved through WebRTC")
        page.click("#stop")
        assert host.wait(timeout=15)==0
        browser.close()
        print("PASS: packaged host, Chromium playback, disconnect")
finally:
    if host.poll() is None:
        host.kill()
        host.wait()
