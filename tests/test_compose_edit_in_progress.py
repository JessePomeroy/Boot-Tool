"""Compose: something else is done while an edited text is still being drawn (a quarter of a second, or longer)."""
import pytest

from boottool import fonts

from test_compose import _make_font, server  # noqa: F401 (server is a fixture)

TEXT = "Compose._api.getL().art.children.find(c => c.data.kind === 'text')"
LETTERS = "Compose._api.getL().art.children.reduce((n, c) => n + (c.pathData ? c.pathData.match(/M/gi).length : 0), 0)"


@pytest.fixture
def page(server):
    """Compose, with the letter A (a plain upright block in the test font) on the page and selected."""
    sync_api = pytest.importorskip("playwright.sync_api")
    _make_font(fonts.user_folder() / "TestSans.ttf")
    fonts.listing(refresh=True)
    with sync_api.sync_playwright() as p:
        b = p.chromium.launch()
        page = b.new_page(viewport={"width": 1400, "height": 900})
        errs = []
        page.on("pageerror", lambda e: errs.append(str(e)))
        page.goto(server + "/")
        page.click('a[data-t="compose"]')
        page.wait_for_function("typeof Compose !== 'undefined' && Compose._S.ready && Compose._S.fonts")
        page.evaluate("""async () => {
          const A = Compose._api, S = Compose._S;
          S.font = S.fonts.find(f => f.family === 'Test Sans'); S.text.text = 'A'; S.text.size = 72;
          await A.addText(new paper.Point(60, 60));
          A.select([A.getL().art.lastChild]);
        }""")
        yield page
        assert not errs, errs
        b.close()


def _box(page, label):
    """The box in the side panel with this label."""
    n = page.evaluate("l => [...document.querySelectorAll('.cell input')].findLastIndex(i => (i.closest('label,div') || {}).textContent.trim() === l)", label)
    assert n >= 0, label
    return page.locator(".cell input").nth(n)


def _type_in(page, label, value):
    box = _box(page, label)
    box.fill(str(value))
    box.press("Enter")


def _hold(page):
    """From here on the drawn text is kept back; returns what lets it through."""
    held, holding = [], [True]
    page.route("**/api/text", lambda r: held.append(r) if holding else r.continue_())

    def let_through():
        for _ in range(200):
            if held:
                break
            page.wait_for_timeout(50)
        holding.clear()
        for r in held:
            r.continue_()
    return let_through


def _sent_to_print(page):
    """Presses "Send to Print", and returns how many separate letters stand in the picture that is sent."""
    page.evaluate("""() => { window.load = async f => {
      const im = await createImageBitmap(f), c = document.createElement('canvas'); c.width = im.width; c.height = im.height;
      const g = c.getContext('2d'); g.drawImage(im, 0, 0); const d = g.getImageData(0, 0, c.width, c.height).data; let n = 0, was = false;
      for (let x = 0; x < c.width; x++) { let on = false; for (let y = 0; y < c.height && !on; y += 4) on = d[(y * c.width + x) * 4] < 128; if (on && !was) n++; was = on; }
      window.__sent = n; }; }""")
    page.click("text=/^Send to Print/")
    page.wait_for_function("window.__sent !== undefined", timeout=20000)
    return page.evaluate("window.__sent")


def test_send_to_print_sends_what_was_just_typed(page):
    page.fill("#side textarea", "AAA")
    assert _sent_to_print(page) == 3                                       # it was the one letter from before


def test_send_to_print_waits_for_text_typed_on_the_page(page):
    let_through = _hold(page)
    page.evaluate("() => { Compose._S.text.text = 'AA'; Compose._api.addText(new paper.Point(60, 120)); }")   # (not waited for)
    page.evaluate("() => { window.__letters = null; window.load = async () => { window.__letters = %s; }; }" % LETTERS)
    page.click("text=/^Send to Print/")
    page.wait_for_timeout(1500)
    assert page.evaluate("window.__letters") is None                       # it waits (the page was sent without the new text)
    let_through()
    page.wait_for_function("window.__letters", timeout=20000)
    assert page.evaluate("window.__letters") == 3                          # the letter that was there, and the two new ones


def test_a_plain_shape_is_made_of_what_was_just_typed(page):
    """The letters changed a moment after the text had been turned into a shape."""
    let_through = _hold(page)
    page.fill("#side textarea", "AAA")
    page.click("text=Turn into a plain shape")
    assert page.evaluate("Compose._api.getL().art.lastChild.data.kind") == "text"   # not yet: it was a shape of the old letter here
    let_through()
    page.wait_for_function("Compose._api.getL().art.lastChild.data.kind === 'shape'", timeout=20000)
    assert page.evaluate(LETTERS) == 3
    page.wait_for_timeout(600)
    assert page.evaluate(LETTERS) == 3


def test_a_button_does_its_work_on_what_was_selected_when_it_was_pressed(page):
    page.evaluate("""() => { const A = Compose._api, r = new paper.Path.Rectangle(new paper.Point(20, 20), new paper.Size(20, 20));
      r.fillColor = '#f00'; r.data = {kind: 'shape', name: 'R'}; A.getL().art.insertChild(0, r); A.commit(); }""")
    let_through = _hold(page)
    page.fill("#side textarea", "AAA")
    page.click("#side .cells.wrap span:text-is('Duplicate')")
    page.evaluate("() => { const A = Compose._api; A.select([A.getL().art.firstChild]); }")   # the square, before the text is drawn
    let_through()
    page.wait_for_function("Compose._api.getL().art.children.length === 3", timeout=20000)
    assert page.evaluate("Compose._api.getL().art.children.map(c => c.data.kind).sort().join()") == "shape,text,text"
    assert page.evaluate(LETTERS) == 1 + 3 + 3                             # (the square counts as one)


def test_undo_never_mixes_old_letters_with_the_new_wording(page):
    page.evaluate("""() => { const A = Compose._api, L = A.getL(), r = new paper.Path.Rectangle(new paper.Point(20, 20), new paper.Size(20, 20));
      r.fillColor = '#f00'; r.data = {kind: 'shape', name: 'R'}; L.art.insertChild(0, r); A.commit(); }""")
    let_through = _hold(page)
    page.evaluate(f"() => {{ const A = Compose._api; A.retext({TEXT}, {{text: 'AAA'}}); A.select([A.getL().art.firstChild]); }}")
    page.keyboard.press("Delete")                                          # while the text is still being drawn
    let_through()
    page.wait_for_function(LETTERS + " === 3", timeout=20000)
    page.keyboard.press("Control+z")                                       # back to: deleted, the text not redrawn yet
    assert page.evaluate(LETTERS) == 1
    assert page.evaluate(TEXT + ".data.text.text") == "A"                  # it said AAA here
    page.keyboard.press("Control+Shift+z")
    assert page.evaluate(LETTERS) == 3 and page.evaluate(TEXT + ".data.text.text") == "AAA"


def test_a_width_typed_while_the_text_is_being_drawn_is_the_width_it_gets(page):
    let_through = _hold(page)
    page.evaluate(f"Compose._api.retext({TEXT}, {{size: 36}})")
    _type_in(page, "Width", 50)
    let_through()
    page.wait_for_function(f"Math.abs({TEXT}.bounds.width - 50) < 0.05", timeout=20000)
    page.wait_for_timeout(500)
    assert abs(page.evaluate(TEXT + ".bounds.width") - 50) < 0.05          # it ended up the size that was asked for before


def test_text_made_larger_by_hand_while_it_is_being_drawn_stays_that_large(page):
    before = page.evaluate(TEXT + ".bounds.width")
    let_through = _hold(page)
    page.evaluate(f"Compose._api.retext({TEXT}, {{size: 36}})")            # half as large,
    page.wait_for_timeout(500)
    page.evaluate(f"() => {{ const b = {TEXT}.bounds; Compose._api.setBounds(b.x, b.y, b.width * 3, b.height * 3); }}")   # and on its way made three times as large
    let_through()
    page.wait_for_function(f"Math.abs({TEXT}.bounds.width - {before * 1.5}) < 0.05", timeout=20000)
    assert abs(page.evaluate(TEXT + ".data.text.size") - 108) < 0.01
