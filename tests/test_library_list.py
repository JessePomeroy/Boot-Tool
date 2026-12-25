"""The Library and Prints lists, asked for at the very moment one of their items changes."""
import base64
import io
import threading

import pytest
from PIL import Image

from boottool import library, prints

SVG = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 10 10"><path d="M0 0h5v5z"/></svg>'


@pytest.fixture
def meanwhile(monkeypatch):
    """meanwhile(module, change): the next list finds the files, then `change` runs, and only then are they looked at."""
    threads = []

    def arrange(module, change):
        real = module.folder()

        class Folder(type(real)):
            def glob(self, pattern):
                found = list(real.glob(pattern))
                if not threads:
                    threads.append(threading.Thread(target=change))
                    threads[0].start()
                    threads[0].join(1)                                     # (a rename may have to wait until the list is done)
                return found
        monkeypatch.setattr(module, "folder", lambda: Folder(real))
        return threads
    yield arrange
    for t in threads:
        t.join(20)


def _names(module):
    return sorted(i["name"] for i in module.listing())


def test_an_item_being_renamed_stays_in_the_library_list(meanwhile):
    """The whole list failed ("no such file"), and the page kept showing the old one."""
    library.save("badge", SVG)
    library.save("star", SVG)
    threads = meanwhile(library, lambda: library.rename("badge.svg", "crest"))
    assert _names(library) in (["badge.svg", "star.svg"], ["crest.svg", "star.svg"])   # under one name or the other
    threads[0].join(20)
    assert _names(library) == ["crest.svg", "star.svg"]


def test_an_item_deleted_meanwhile_does_not_spoil_the_library_list(meanwhile):
    library.save("badge", SVG)
    library.save("star", SVG)
    meanwhile(library, (library.folder() / "badge.svg").unlink)            # (in the Finder, say)
    assert _names(library) == ["star.svg"]


def test_a_print_deleted_meanwhile_does_not_spoil_the_prints_list(meanwhile):
    b = io.BytesIO()
    Image.new("RGBA", (4, 4)).save(b, "PNG")
    for name in ("one", "two"):
        prints.save(name, base64.b64encode(b.getvalue()).decode(), 100, 100)
    meanwhile(prints, lambda: prints.delete("one.png"))
    assert _names(prints) == ["two.png"]
