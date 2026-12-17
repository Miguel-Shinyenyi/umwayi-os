"""Muse try 8, part 11: the accounts pages. Guards over accounts-ui/, stdlib only."""

import re
import unittest
from pathlib import Path

from umwayi.accountchat import _check_secret

ROOT = Path(__file__).resolve().parent.parent
UI = ROOT / "accounts-ui"
ROUTES = ROOT / "docs" / "accounts-routes.md"

PAGES = ["index.html", "projects.html", "project.html", "tools.html",
         "report.html", "admin.html"]


def route_paths():
    """The route table's method paths, queries stripped, {name} as {x}."""
    out = set()
    for line in ROUTES.read_text(encoding="utf-8").splitlines():
        if not line.startswith("|"):
            continue
        first = line.split("|")[1].strip()
        parts = first.split(None, 1)
        if len(parts) != 2 or "/" not in parts[1]:
            continue
        path = parts[1].split("?", 1)[0]
        out.add(re.sub(r"\{[^}]*\}", "{x}", path))
    return out


def api_literals():
    """String literals starting with /api/ in the pages and the script."""
    found = []
    for name in PAGES + ["app.js"]:
        src = (UI / name).read_text(encoding="utf-8")
        for match in re.finditer(r"""(?:"([^"\n]*)"|'([^'\n]*)'|`([^`]*?)`)""", src):
            text = match.group(1) if match.group(1) is not None else (
                match.group(2) if match.group(2) is not None else match.group(3))
            if text.startswith("/api/"):
                norm = re.sub(r"\$\{[^}]*\}", "{x}", text).split("?", 1)[0]
                found.append(re.sub(r"\{[^}]*\}", "{x}", norm))
    return found


class PagesTests(unittest.TestCase):
    def test_every_page_named_in_the_contract_exists(self):
        for name in PAGES + ["app.js", "style.css"]:
            self.assertTrue((UI / name).is_file(), name)

    def test_every_api_path_exists_in_the_route_table(self):
        routes = route_paths()
        self.assertTrue(routes, "the contract table must parse")
        lits = api_literals()
        self.assertTrue(lits, "the pages must call api paths")
        for lit in lits:
            self.assertIn(lit, routes, lit)

    def test_no_plain_http_url(self):
        for name in PAGES + ["app.js"]:
            src = (UI / name).read_text(encoding="utf-8")
            self.assertNotIn("http://", src, name)

    def test_no_secret_shape(self):
        for name in PAGES + ["app.js", "style.css"]:
            src = (UI / name).read_text(encoding="utf-8")
            try:
                _check_secret(src)
            except Exception as err:
                self.fail("%s: %s" % (name, err))

    def test_inner_html_only_with_escaped_render_output(self):
        for name in PAGES + ["app.js"]:
            for lineno, line in enumerate((UI / name).read_text(encoding="utf-8").splitlines(), 1):
                if "innerHTML" in line or "insertAdjacentHTML" in line:
                    self.assertTrue("esc(" in line or "render" in line,
                                    "%s:%d: %s" % (name, lineno, line.strip()))

    def test_no_inline_event_handlers(self):
        for name in PAGES:
            for lineno, line in enumerate((UI / name).read_text(encoding="utf-8").splitlines(), 1):
                self.assertIsNone(re.search(r"""\son\w+\s*=""", line), "%s:%d" % (name, lineno))

    def test_no_inline_script_block(self):
        for name in PAGES:
            for match in re.finditer(r"<script\b[^>]*>", (UI / name).read_text(encoding="utf-8")):
                self.assertIn("src=", match.group(0), name)

    def test_meta_client_id_holds_the_placeholder(self):
        src = (UI / "index.html").read_text(encoding="utf-8")
        self.assertIn('name="client-id"', src)
        self.assertIn("CLIENT_ID_HERE", src)

    def test_no_eval(self):
        for name in PAGES + ["app.js"]:
            src = (UI / name).read_text(encoding="utf-8")
            self.assertIsNone(re.search(r"\beval\s*\(", src), name)

    def test_fetch_is_called_only_by_api(self):
        app = (UI / "app.js").read_text(encoding="utf-8")
        self.assertEqual(len(re.findall(r"fetch\(", app)), 1)
        for name in PAGES:
            src = (UI / name).read_text(encoding="utf-8")
            self.assertNotIn("fetch(", src, name)


if __name__ == "__main__":
    unittest.main()
