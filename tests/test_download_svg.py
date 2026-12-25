"""The "Download SVG" button in Convert."""
import pytest

from test_compose import server  # noqa: F401 (a fixture)


def test_download_svg_waits_for_the_picture_after_print(server, lineart):
    """Back from Print, the button could be pressed before the picture was traced again, and what it
    saved was the page of plates from Print."""
    sync_api = pytest.importorskip("playwright.sync_api")
    with sync_api.sync_playwright() as p:
        b = p.chromium.launch()
        page = b.new_page(viewport={"width": 1400, "height": 900})
        errs = []
        page.on("pageerror", lambda e: errs.append(str(e)))
        page.goto(server + "/")
        page.set_input_files("#file", str(lineart))
        page.wait_for_selector("#dl:not([disabled])", timeout=60000)
        traced = page.evaluate("svgText")
        page.click('a[data-t="print"]')
        page.wait_for_function("lastRes && lastRes.plates.length", timeout=60000)
        waiting = []
        page.route("**/api/trace", lambda r: waiting.append(r))            # the new trace takes its time
        page.click('a[data-t="convert"]')
        page.wait_for_function("document.querySelector('#dl').style.display !== 'none'")
        assert page.evaluate("svgText") != traced                          # (what is here now is still the page from Print)
        assert page.is_disabled("#dl")
        for _ in range(100):
            if waiting:
                break
            page.wait_for_timeout(50)
        waiting[0].continue_()
        page.wait_for_selector("#dl:not([disabled])", timeout=60000)
        assert page.evaluate("svgText") == traced
        page.unroute("**/api/trace")
        page.click('a[data-t="help"]')                                     # and it comes back by itself after any other tab
        page.click('a[data-t="convert"]')
        page.wait_for_selector("#dl:not([disabled])", timeout=60000)
        assert page.evaluate("svgText") == traced
        assert not errs, errs
        b.close()
