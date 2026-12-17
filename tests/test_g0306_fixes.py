"""G-0306: the guide's points on the merged accounts app, and the pages-to-routes bug found by running it.

Each test can fail: it was written against the behaviour the point asks for."""
from __future__ import annotations

import re
import unittest
from pathlib import Path
from urllib.parse import urljoin

from tests.test_muse_try_08_routes import NOW, call, make_ctx

REPO = Path(__file__).resolve().parent.parent
UI = REPO / "accounts-ui"


def served_like_modal_web():
    """The static mapping as deploy/modal_web.py loads it: bare file names, only .html .js .css."""
    return {p.name: p.read_bytes() for p in sorted(UI.iterdir()) if p.is_file() and p.suffix in (".html", ".js", ".css")}


class PagesReachTheirFilesTests(unittest.TestCase):
    def test_every_local_reference_of_every_page_is_served_with_200(self):
        ctx, *_ = make_ctx(self, static=served_like_modal_web())
        pages = sorted(UI.glob("*.html"))
        self.assertTrue(pages)
        seen = 0
        for page in pages:
            html = page.read_text(encoding="utf-8")
            for ref in re.findall(r"""(?:src|href)=["']([^"']+)["']""", html):
                if re.match(r"(?i)(https?:|//|#|mailto:|data:)", ref):
                    continue
                path = urljoin("/" + page.name, ref).split("#", 1)[0].split("?", 1)[0]
                status, _, body, _ = call(ctx, "GET", path)
                self.assertEqual(status, 200, "%s refers to %s" % (page.name, ref))
                self.assertTrue(body)
                seen += 1
        self.assertGreater(seen, 12)  # a stylesheet, a script and the nav of every page

    def test_a_script_is_served_only_under_static(self):
        ctx, *_ = make_ctx(self, static=served_like_modal_web())
        self.assertEqual(call(ctx, "GET", "/static/app.js")[0], 200)
        self.assertEqual(call(ctx, "GET", "/static/style.css")[0], 200)
        self.assertEqual(call(ctx, "GET", "/app.js")[0], 404)
        self.assertEqual(call(ctx, "GET", "/static/nope.js")[0], 404)

    def test_no_page_refers_to_a_file_that_does_not_exist(self):
        for page in UI.glob("*.html"):
            self.assertNotIn(".png", page.read_text(encoding="utf-8"), page.name)


if __name__ == "__main__":
    unittest.main()
