"""Optional local Chrome regression. Run python check_web.py with Playwright installed."""

import multiprocessing
import subprocess
import tempfile
import time
from pathlib import Path


def check(browser, url, clip):
    t = browser.new_page(
        viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=True
    )
    errors = []
    t.on("pageerror", lambda exc: errors.append(str(exc)))
    t.on("dialog", lambda dialog: dialog.accept())
    t.goto(url, wait_until="networkidle")
    t.locator("#file").set_input_files(clip)
    t.wait_for_selector("#image")
    t.fill("#head", "0.2")
    t.locator("#head").blur()
    t.wait_for_selector("#submit:enabled")
    assert t.evaluate("anchor") == 6
    t.locator("#next").tap()
    t.wait_for_selector("#submit:enabled")
    assert t.evaluate("anchor") == 7
    t.locator('[data-mode="point"]').tap()
    t.locator("#image").tap()
    t.select_option("#profile", label="步行强稳")
    assert t.evaluate("mode==='point' && points.length===1")
    t.select_option("#profile", label="盒装防抖")
    rect = t.locator("#image")
    rect.scroll_into_view_if_needed()
    r = rect.bounding_box()

    def move(x, y):
        t.mouse.move(r["x"] + x * r["width"], r["y"] + y * r["height"])

    move(0.65, 0.75)
    t.mouse.down()
    move(0.3, 0.25)
    t.mouse.up()
    assert t.evaluate("box!==null")
    t.locator("#custom").tap()
    t.fill("#subject", "包装主体")
    t.select_option("#profile", label="低裁切")
    t.select_option("#quality", value="480")
    t.locator('[data-method="采样"]').tap()
    state = t.evaluate("config()")
    assert (
        state["box"]
        and state["subject"] == "包装主体"
        and state["anchor"] == 7
        and state["width"] == 480
    )
    t.emulate_media(reduced_motion="reduce")
    t.reload(wait_until="networkidle")
    t.wait_for_selector("#image")
    assert t.evaluate("config()") == state and t.is_visible("#reset")
    assert (
        t.evaluate("getComputedStyle(document.querySelector('#panel')).animationName")
        == "none"
    )
    for width in (320, 360, 390, 768):
        t.set_viewport_size(dict(width=width, height=840))
        assert t.evaluate("document.documentElement.scrollWidth<=innerWidth")
    t.locator("#file").set_input_files(clip)

    def until(expr):
        deadline = time.monotonic() + 50
        while not t.evaluate(expr):
            if time.monotonic() > deadline:
                raise AssertionError([expr, t.locator("#error").inner_text(), errors])
            t.wait_for_timeout(100)

    until("library.size===2 && [...library.values()].every(d=>d.state==='ready')")
    t.wait_for_selector("#submit:enabled")
    t.fill("#head", "0.1")
    t.locator("#head").blur()
    t.wait_for_selector("#submit:enabled")
    t.locator("#trimAll").tap()
    t.wait_for_selector("#submit:enabled")
    t.locator("#guide:enabled").tap()
    t.wait_for_selector("#submit:enabled")
    assert t.evaluate("anchor===3&&mode==='box'&&!box")
    rect.scroll_into_view_if_needed()
    r = rect.bounding_box()
    move(0.25, 0.2)
    t.mouse.down()
    move(0.66, 0.6)
    t.mouse.up()
    assert t.evaluate(
        "[...library.values()].every(d=>d.params.box&&d.params.head===0.1)"
    )
    assert t.evaluate("document.documentElement.scrollWidth<=innerWidth")
    t.locator("#all:enabled").tap()
    until("[...library.values()].every(d=>d.state==='done')")
    assert t.is_visible("#download")
    assert not errors, errors
    t.close()


if __name__ == "__main__":
    multiprocessing.freeze_support()
    from playwright.sync_api import sync_playwright
    import lan

    with tempfile.TemporaryDirectory() as directory, sync_playwright() as pw:
        clip = Path(directory) / "sample.mp4"
        subprocess.run(
            [
                "ffmpeg",
                "-v",
                "error",
                "-f",
                "lavfi",
                "-i",
                "testsrc2=size=360x640:rate=30:duration=1.2",
                "-c:v",
                "libx264",
                str(clip),
            ],
            check=True,
        )
        host = lan.Host("127.0.0.1/32", 8794)
        try:
            browser = pw.chromium.launch(
                channel="chrome", headless=True, args=["--no-proxy-server"]
            )
            check(browser, host.url, clip)
            browser.close()
        finally:
            host.stop()
            assert host.done.wait(15)
    print("LAN edits, refresh and reduced motion passed")
