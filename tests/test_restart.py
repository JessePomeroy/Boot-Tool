"""Boot Tool is closed and started again while its page stays open in the browser."""
import json
import threading

import pytest

from boottool.ui import make_server


def _start(port=0):
    srv = make_server("127.0.0.1", port)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv


def test_the_open_page_goes_on_after_boot_tool_is_started_again(lineart):
    """The new Boot Tool doesn't know the picture: every slider and download said "unknown image id"
    until the picture was opened again. Now the page sends it again by itself."""
    sync_api = pytest.importorskip("playwright.sync_api")
    srv = _start()
    port = srv.server_address[1]

    def started_again():
        nonlocal srv
        srv.shutdown()
        srv.server_close()
        srv = _start(port)
    try:
        with sync_api.sync_playwright() as p:
            b = p.chromium.launch()
            page = b.new_page(viewport={"width": 1400, "height": 900})
            errs = []
            page.on("pageerror", lambda e: errs.append(str(e)))
            page.goto(f"http://127.0.0.1:{port}/")
            page.set_input_files("#file", str(lineart))
            page.wait_for_function("lastShown && imageId", timeout=60000)
            first = page.evaluate("imageId")

            started_again()                                                # in Convert: a slider is moved
            page.evaluate("lastShown = null; P.convert.speckle = 9; schedule()")
            page.wait_for_function("lastShown", timeout=60000)
            assert page.evaluate("imageId") != first
            assert page.evaluate("document.querySelector('#toast').style.display") != "block"   # and nothing complains

            page.click('a[data-t="print"]')
            page.wait_for_function("lastRes && lastRes.plates.length", timeout=60000)
            started_again()                                                # in Print: straight to a download
            with page.expect_download(timeout=60000) as d:
                page.evaluate("dl('svg')")
            assert "<svg" in open(d.value.path(), encoding="utf-8").read()[:500]
            with page.expect_response("**/api/plates", timeout=60000) as r:   # and the page has the new id for what comes next
                page.evaluate("run()")
            assert r.value.status == 200 and json.loads(r.value.body())["plates"]
            assert not errs, errs
            b.close()
    finally:
        srv.shutdown()
        srv.server_close()


def test_other_refusals_are_passed_on_as_they_are(lineart):
    """Only a forgotten picture is sent again: any other refusal is shown, once."""
    sync_api = pytest.importorskip("playwright.sync_api")
    srv = _start()
    try:
        with sync_api.sync_playwright() as p:
            b = p.chromium.launch()
            page = b.new_page(viewport={"width": 1400, "height": 900})
            page.goto(f"http://127.0.0.1:{srv.server_address[1]}/")
            page.set_input_files("#file", str(lineart))
            page.wait_for_function("lastShown && imageId", timeout=60000)
            asked = []
            page.on("request", lambda r: asked.append(r.url.rsplit("/", 1)[1]) if r.method == "POST" else None)
            page.click('a[data-t="print"]')
            page.wait_for_function("lastRes && lastRes.plates.length", timeout=60000)
            asked.clear()
            page.evaluate("P.print.render = 'screen'; P.print.lpi = 100; P.print.ppi = 72; run()")   # more dots than it makes
            page.wait_for_function("/too (many|low)/.test(document.querySelector('#toast').textContent)", timeout=60000)
            assert [a for a in asked if a != "save"] == ["plates"]               # (Convert saves to the library in its own time)
            b.close()
    finally:
        srv.shutdown()
        srv.server_close()
