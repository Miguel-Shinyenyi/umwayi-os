"""E37-25: the agy probe reads a usage limit (exit 3, quota reached) as a usage limit, not as not signed in."""
import json
import os
import tempfile
import types
import unittest

from deploy import signin_assist as sa

QUOTA = ('{"status":"ERROR","error":"Individual quota reached. Please upgrade your subscription to increase your limits. '
         'Resets in 123h33m30s."}\nAGY_ERROR: {"short_error":"RESOURCE_EXHAUSTED (code 429): Individual quota reached. ",'
         '"status":"RESOURCE_EXHAUSTED","error_code":429}')


def runner_of(code, text):
    def run(argv, **kw):
        return types.SimpleNamespace(returncode=code, stdout=text.encode(), stderr=b"")
    return run


def state(text, code=3, notes=None):
    return sa.state_of("agy", "/h", {}, runner_of(code, text), which=lambda p: "/bin/" + p, notes=notes)


class AgyQuota(unittest.TestCase):
    def test_quota_text_is_out_of_usage(self):
        notes = {}
        self.assertEqual(state(QUOTA, notes=notes), sa.OUT_OF_USAGE)
        self.assertEqual(notes["agy"], 124)  # 123h33m30s rounds to 124 h

    def test_reset_hours(self):
        self.assertEqual(sa.reset_hours("Resets in 69h19m14s."), 69)
        self.assertEqual(sa.reset_hours("Resets in 2d 3h"), 51)
        self.assertIsNone(sa.reset_hours("no time here"))

    def test_real_not_logged_in_is_still_not_signed(self):
        self.assertEqual(state("Error: not logged in. Please log in again.", code=1), sa.NOT_SIGNED)
        self.assertEqual(state("quota reached but 401 unauthorized", code=1), sa.NOT_SIGNED)

    def _main(self, text):
        home = tempfile.mkdtemp()
        rel = sa.login_paths("agy")[0]
        path = os.path.join(home, rel)
        os.makedirs(os.path.dirname(path) or home, exist_ok=True)
        with open(path, "w") as f:
            f.write("x")
        lines, asked = [], []
        rc = sa.main(["--home", home, "--only", "agy"], environ={}, out=lines.append, ask=lambda q: asked.append(q) or "y",
                     tty=True, runner=runner_of(*self._r), which=lambda p: "/bin/" + p, call=lambda *a, **k: 0)
        return rc, lines, asked, os.path.exists(path)

    def test_main_keeps_login_files_when_out_of_usage(self):
        self._r = (3, QUOTA)
        rc, lines, asked, exists = self._main(QUOTA)
        self.assertTrue(exists)
        self.assertEqual(asked, [])
        self.assertIn("agy: out of usage, resets in about 124 h. Signed in: no sign in and no login file change is needed.", lines)
        self.assertEqual(rc, 0)

    def test_main_still_deletes_stale_files_when_not_signed(self):
        self._r = (1, "Error: not logged in")
        rc, lines, asked, exists = self._main("")
        self.assertFalse(exists)
        self.assertEqual(len(asked), 1)


if __name__ == "__main__":
    unittest.main()
