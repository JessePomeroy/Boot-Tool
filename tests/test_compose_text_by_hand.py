"""Compose: text that is resized, turned or flipped by hand, alone or in a group, and edited afterwards."""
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


def _in_a_group(page):
    """The text and a small square are grouped, and the group is selected."""
    page.evaluate(f"""() => {{ const A = Compose._api, L = A.getL(), t = {TEXT}, r = new paper.Path.Rectangle(new paper.Point(20, 20), new paper.Size(20, 20));
      r.fillColor = '#f00'; r.data = {{kind: 'shape', name: 'R'}}; L.art.insertChild(0, r); A.commit(); A.select([r, t]); A.group(); }}""")


def _edited(page, change="{spacing: 1}"):
    """The text's width and height before and after an edit that keeps its one letter."""
    size = f"(() => {{ const b = {TEXT}.bounds; return [b.width, b.height]; }})()"
    was = page.evaluate(size)
    page.evaluate(f"() => {{ window.__d = {TEXT}.pathData; Compose._api.commit(); window.__h = Compose._api.hist(); Compose._api.retext({TEXT}, {change}); }}")
    page.wait_for_function("Compose._api.hist() > window.__h", timeout=20000)   # (drawn)
    return was, page.evaluate(size)


def test_the_size_box_follows_the_text(page):
    """Resized with the Width box or by dragging, the text's Size box went on showing the old size."""
    assert _box(page, "Size (pt)").input_value() == "72"
    _type_in(page, "Width", float(_box(page, "Width").input_value()) * 2)
    assert float(_box(page, "Size (pt)").input_value()) == pytest.approx(144, abs=0.3)
    _type_in(page, "Size (pt)", 72)                                        # typing the old number back does something again
    page.wait_for_function(f"Math.abs({TEXT}.bounds.height - 0.7 * 25.4) < 0.05", timeout=20000)   # (the letter is 0.7 em tall)
    assert _box(page, "Size (pt)").input_value() == "72"
    box = _box(page, "Size (pt)")
    box.fill("9")                                                          # typed, not entered yet: left alone
    page.evaluate(f"() => {{ const b = {TEXT}.bounds; Compose._api.setBounds(b.x + 5, b.y, b.width, b.height); }}")
    assert box.input_value() == "9"


def test_text_turned_in_a_group_stays_turned_when_it_is_edited(page):
    _in_a_group(page)
    page.evaluate("() => { Compose._api.rotateSel(90); Compose._api.ungroup(); }")
    was, now = _edited(page)
    assert was[0] > was[1] * 1.5                                           # the upright letter lies on its side,
    assert now == pytest.approx(was, abs=0.05)                             # and still does (it stood up again)


def test_text_resized_in_a_group_stays_that_large_when_it_is_edited(page):
    _in_a_group(page)
    page.evaluate("() => { const b = Compose._S.sel[0].bounds; Compose._api.setBounds(b.x, b.y, b.width * 2, b.height * 2); Compose._api.ungroup(); }")
    was, now = _edited(page)
    assert was[1] == pytest.approx(2 * 0.7 * 25.4, abs=0.05) and now == pytest.approx(was, abs=0.05)


def test_text_flipped_in_a_group_is_a_shape_like_any_flipped_text(page):
    _in_a_group(page)
    page.click("text=Flip ↔")
    page.evaluate("Compose._api.ungroup()")
    assert page.evaluate("Compose._api.getL().art.children.map(c => c.data.kind)") == ["shape", "shape"]


def test_text_dragged_larger_or_turned_with_the_mouse_in_a_group(page):
    """The same with the handles on the page instead of the boxes."""
    _in_a_group(page)
    at = """p => { const r = document.querySelector('#cwrap canvas').getBoundingClientRect(), v = paper.view.projectToView(new paper.Point(p[0], p[1])); return [r.left + v.x, r.top + v.y]; }"""
    x, y, w, h = page.evaluate("(() => { const b = Compose._S.sel[0].bounds; return [b.x, b.y, b.width, b.height]; })()")

    def drag(a, b):
        (x0, y0), (x1, y1) = page.evaluate(at, a), page.evaluate(at, b)
        page.mouse.move(x0, y0)
        page.mouse.down()
        page.mouse.move((x0 + x1) / 2, (y0 + y1) / 2)
        page.mouse.move(x1, y1)
        page.mouse.up()
    drag([x + w, y + h], [x + 1.5 * w, y + 1.5 * h])                       # the corner: half as large again
    size = page.evaluate("Compose._S.sel[0].children.find(c => c.data.kind === 'text').data.text.size")
    k = page.evaluate("Compose._S.sel[0].bounds.height") / h
    assert k > 1.3 and size == pytest.approx(72 * k, rel=0.01)
    before = page.evaluate("Compose._api.hist()")
    turn = page.evaluate("(() => { const b = Compose._S.sel[0].bounds; return [b.center.x, b.center.y, b.y, b.height, 1 / paper.view.zoom]; })()")
    cx, cy, top, high, px = turn
    drag([cx, top - 26 * px], [cx + high / 2 + 22 * px, cy])               # the round handle above it: a quarter turn
    assert page.evaluate("Compose._api.hist()") > before
    rot = page.evaluate("Compose._S.sel[0].children.find(c => c.data.kind === 'text').data.text.rot")
    assert rot == pytest.approx(90, abs=3)
