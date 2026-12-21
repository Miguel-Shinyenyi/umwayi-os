"""G-0412 (owner evidence 2026-12-21, round 6): the login write back said `refused: 1` and `not named (the write itself failed)` every
round, and a Hermes test failed with `No access token found for Nous Portal login`. `write_back_reasons` now names the CLI and one
fixed word for every refused or failed path, and a refreshed Hermes token pair (`auth.json`, `shared/nous_auth.json`) is kept before
the write back collects it, on every way a slice ends. Every byte here is a planted word, never a credential."""
from __future__ import annotations

import errno
import os
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))

from deploy import container, logins  # noqa: E402

IS_ROOT = hasattr(os, "geteuid") and os.geteuid() == 0


class Volume(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.mount = Path(self.tmp.name) / "vol"

    def put(self, rel, data=b"old"):
        path = self.mount / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        return path

    def run_back(self, payload):
        return logins.write_back_reasons(self.mount, payload)


class ReasonTests(Volume):
    def test_a_good_write_names_nothing(self):
        self.put(".codex/auth.json")
        self.assertEqual(self.run_back({".codex/auth.json": b"new"}), (1, 0, []))
        self.assertEqual((self.mount / ".codex/auth.json").read_bytes(), b"new")

    def test_write_back_keeps_its_two_counts(self):
        self.put(".codex/auth.json")
        self.assertEqual(logins.write_back(self.mount, {".codex/auth.json": b"new", ".codex/x": b"y"}), (1, 1))

    @unittest.skipIf(IS_ROOT, "a root user ignores file modes")
    def test_a_folder_that_cannot_be_written_is_permission(self):
        self.put(".kimi-code/token")
        os.chmod(self.mount / ".kimi-code" / "token", 0o400)
        os.chmod(self.mount / ".kimi-code", 0o500)
        self.addCleanup(os.chmod, self.mount / ".kimi-code", 0o700)
        self.assertEqual(self.run_back({".kimi-code/token": b"new"}), (0, 1, ["kimi (permission)"]))
        self.assertEqual((self.mount / ".kimi-code/token").read_bytes(), b"old", "the old bytes stay whole")

    def test_a_file_that_is_not_on_the_volume_is_missing_parent(self):
        self.mount.mkdir()
        self.assertEqual(self.run_back({".codex/auth.json": b"new"}), (0, 1, ["codex (missing_parent)"]))
        self.put(".vibe/other")
        self.assertEqual(self.run_back({".vibe/config.toml": b"new"}), (0, 1, ["vibe (missing_parent)"]))

    def test_a_leftover_temporary_file_is_cleared_and_never_refuses(self):
        self.put(".codex/auth.json")
        self.put(".codex/.auth.json.tmp", b"half")
        self.assertEqual(self.run_back({".codex/auth.json": b"new"}), (1, 0, []))
        self.assertFalse((self.mount / ".codex/.auth.json.tmp").exists())

    def test_a_temporary_name_that_cannot_be_cleared_still_keeps_the_bytes_in_place(self):
        self.put(".codex/auth.json")
        (self.mount / ".codex/.auth.json.tmp").mkdir()
        (self.mount / ".codex/.auth.json.tmp/inner").write_bytes(b"x")
        self.assertEqual(self.run_back({".codex/auth.json": b"new"}), (1, 0, []))
        self.assertEqual((self.mount / ".codex/auth.json").read_bytes(), b"new")

    def test_a_volume_that_will_not_rename_still_keeps_the_bytes(self):
        self.put(".codex/auth.json")
        with mock.patch.object(logins.os, "replace", side_effect=OSError(errno.EPERM, "no rename")):
            self.assertEqual(self.run_back({".codex/auth.json": b"new"}), (1, 0, []))
        self.assertEqual((self.mount / ".codex/auth.json").read_bytes(), b"new")
        self.assertFalse((self.mount / ".codex/.auth.json.tmp").exists())

    def test_a_volume_that_cannot_sync_still_keeps_the_bytes(self):
        self.put(".codex/auth.json")
        with mock.patch.object(logins.os, "fsync", side_effect=OSError(errno.EINVAL, "no sync")):
            self.assertEqual(self.run_back({".codex/auth.json": b"new"}), (1, 0, []))

    def test_a_full_volume_is_no_space_and_the_old_bytes_stay(self):
        self.put(".codex/auth.json")
        with mock.patch.object(logins.os, "write", side_effect=OSError(errno.ENOSPC, "full")):
            self.assertEqual(self.run_back({".codex/auth.json": b"new"}), (0, 1, ["codex (no_space)"]))
        self.assertEqual((self.mount / ".codex/auth.json").read_bytes(), b"old")
        self.assertFalse((self.mount / ".codex/.auth.json.tmp").exists())

    def test_every_failed_call_has_one_fixed_word(self):
        cases = {errno.EACCES: "permission", errno.EPERM: "permission", errno.EROFS: "permission", errno.ENOSPC: "no_space",
                 errno.EEXIST: "exists", errno.ENOENT: "missing_parent", errno.ENOTDIR: "missing_parent", errno.EIO: "os_error"}
        for code, word in cases.items():
            self.assertEqual(logins._errno_word(OSError(code, "x")), word, code)
        self.assertEqual(logins._errno_word(OSError("no errno")), "os_error")
        self.assertTrue(set(cases.values()) <= set(logins.WRITE_REASONS))

    def test_a_failed_write_never_stops_the_other_files(self):
        self.put(".codex/auth.json")
        self.put(".vibe/config.toml")
        real = logins._write_one

        def pick(dest, data):
            if dest.endswith("auth.json"):
                raise RuntimeError("planted")
            return real(dest, data)
        with mock.patch.object(logins, "_write_one", pick):
            self.assertEqual(self.run_back({".codex/auth.json": b"a", ".vibe/config.toml": b"b"}), (1, 1, ["codex (os_error)"]))

    def test_a_payload_over_the_cap_is_too_big_and_over_the_count_is_too_many(self):
        self.put(".codex/auth.json")
        self.assertEqual(self.run_back({".codex/auth.json": b"x" * (logins.MAX_FILE + 1)}), (0, 1, ["codex (too_big)"]))
        for n in range(3):
            self.put(f".vibe/f{n}")
        with mock.patch.object(logins, "MAX_FILES", 2):
            self.assertEqual(self.run_back({f".vibe/f{n}": b"n" for n in range(3)}), (2, 1, ["vibe (too_many)"]))

    def test_a_path_or_kind_the_rules_forbid_is_not_allowed_and_a_symlink_too(self):
        self.put(".codex/auth.json")
        os.symlink(self.mount / ".codex/auth.json", self.mount / ".kimi-code-link")
        outside = Path(self.tmp.name) / "outside"
        outside.write_bytes(b"o")
        self.put(".kimi-code/token")
        os.symlink(outside, self.mount / ".kimi-code" / "link")
        out = self.run_back({"../x": b"1", ".codex/auth.json": "text", ".kimi-code/link": b"2", "other/file": b"3"})
        self.assertEqual(out[:2], (0, 4))
        self.assertEqual(sorted(out[2]), ["codex (not_allowed)", "kimi (not_allowed)", "unknown (not_allowed)"])

    def test_the_words_carry_no_file_name_and_no_value(self):
        self.put(".codex/auth.json", b"planted-old")
        _, _, why = self.run_back({".codex/auth.json": b"x" * (logins.MAX_FILE + 1), ".codex/secret-name.txt": b"planted-new"})
        text = " ".join(why)
        for forbidden in ("auth.json", "secret-name", "planted", "/"):
            self.assertNotIn(forbidden, text)


class LineTests(unittest.TestCase):
    def project(self, home):
        return types.SimpleNamespace(id="toy", user="umwayi-toy", home=str(home))

    def test_the_slice_line_names_the_cli_and_the_word_from_the_saver_and_the_report_counts_it(self):
        lines = []
        with tempfile.TemporaryDirectory() as d:
            base, home = Path(d) / "vol", Path(d) / "home"
            (base / ".vibe").mkdir(parents=True)
            (base / ".vibe/config.toml").write_text("old", encoding="utf-8")
            (home / ".vibe").mkdir(parents=True)
            (home / ".vibe/config.toml").write_text("new", encoding="utf-8")
            refused = container._end_logins(self.project(home), str(base), lambda p: (0, 1, ["vibe (permission)"]), lambda: None, lines.append)
        self.assertEqual(refused, 1)
        self.assertIn("project toy: refreshed sign in files kept on the private Volume: 0, refused: 1.", lines)
        self.assertIn("project toy: sign in files refused: vibe (permission).", lines)
        self.assertFalse(any("not named" in line for line in lines))
        result = {}
        container._note_refused(result, refused)
        self.assertEqual(result, {"sign_in_refused": 1})
        clean = {}
        container._note_refused(clean, 0)
        self.assertEqual(clean, {})


class HermesTokenTests(unittest.TestCase):
    """The rotated Hermes tokens reach the Volume: copied back before the collect, whatever way the slice ended."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name)
        self.vol, self.home = root / "vol", root / "home"
        self.hermes = root / "opt-hermes"
        self.data = self.hermes / "home"
        self.data.mkdir(parents=True)
        patch = mock.patch.object(container, "HERMES_DIR", str(self.hermes))
        patch.start()
        self.addCleanup(patch.stop)
        self.project = types.SimpleNamespace(id="toy", user="umwayi-toy", home=str(self.home))
        for rel in ("auth.json", "shared/nous_auth.json", "config.yaml"):
            self.put(self.vol / ".hermes", rel, b"old " + rel.encode())
        self.lines = []

    def put(self, base, rel, data):
        path = base / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)

    def install(self):
        for rel in ("auth.json", "shared/nous_auth.json", "config.yaml"):
            self.put(self.home / ".hermes", rel, (self.vol / ".hermes" / rel).read_bytes())
        container.hermes_handoff(self.project, lambda argv, **kw: 0, self.lines.append)

    def rotate(self):
        self.put(self.data, "auth.json", b"rotated auth")
        self.put(self.data, "shared/nous_auth.json", b"rotated shared")

    def kept(self, rel):
        return (self.vol / ".hermes" / rel).read_bytes()

    def test_the_handoff_places_the_newest_copy_of_each_file_from_the_login_folder(self):
        self.install()
        for rel in ("auth.json", "shared/nous_auth.json", "config.yaml"):
            self.assertEqual((self.data / rel).read_bytes(), b"old " + rel.encode())

    def test_a_rotated_pair_reaches_the_volume_on_a_normal_end(self):
        self.install()
        self.rotate()
        refused = container._end_logins(self.project, str(self.vol), None, lambda: None, self.lines.append)
        self.assertEqual(refused, 0)
        self.assertEqual(self.kept("auth.json"), b"rotated auth")
        self.assertEqual(self.kept("shared/nous_auth.json"), b"rotated shared")
        self.assertEqual(self.kept("config.yaml"), b"old config.yaml", "an unchanged file is left alone")
        self.assertFalse((self.home / ".hermes").exists(), "no copy stays in the home")

    def test_the_copy_back_runs_before_the_collect_on_every_exit_path(self):
        order = []
        real_keep, real_collect = container.hermes_keep, container.login_store.collect
        with mock.patch.object(container, "hermes_keep", lambda p: (order.append("keep"), real_keep(p))[1]), \
                mock.patch.object(container.login_store, "collect", lambda b, h: (order.append("collect"), real_collect(b, h))[1]):
            self.install()
            self.rotate()
            container._end_logins(self.project, str(self.vol), None, lambda: None, self.lines.append)  # probe only stop, sign in stop, crash, end
        self.assertEqual(order, ["keep", "collect"])
        self.assertEqual(self.kept("auth.json"), b"rotated auth")

    def test_a_second_end_after_an_early_stop_finds_nothing_and_loses_nothing(self):
        self.install()
        self.rotate()
        container._end_logins(self.project, str(self.vol), None, lambda: None, self.lines.append)
        container._end_logins(self.project, str(self.vol), None, lambda: None, self.lines.append)  # the finally of run_slice
        self.assertEqual(self.kept("auth.json"), b"rotated auth")
        self.assertEqual(self.kept("shared/nous_auth.json"), b"rotated shared")

    def test_one_file_that_cannot_be_copied_back_never_stops_the_other(self):
        self.install()
        self.rotate()
        real = container._hermes_copy

        def pick(src_base, dst_base, rel, **kw):
            if rel == "auth.json":
                raise OSError(errno.EACCES, "planted")
            return real(src_base, dst_base, rel, **kw)
        with mock.patch.object(container, "_hermes_copy", pick):
            container._end_logins(self.project, str(self.vol), None, lambda: None, self.lines.append)
        self.assertEqual(self.kept("shared/nous_auth.json"), b"rotated shared")

    def test_a_refused_write_of_the_pair_is_named_by_cli_and_word(self):
        self.install()
        self.rotate()
        saved = []

        def saver(payload):
            saved.append(sorted(payload))
            return 1, 1, ["hermes (permission)"]
        container._end_logins(self.project, str(self.vol), saver, lambda: None, self.lines.append)
        self.assertEqual(saved, [[".hermes/auth.json", ".hermes/shared/nous_auth.json"]])
        self.assertIn("project toy: sign in files refused: hermes (permission).", self.lines)
        self.assertTrue(all("rotated" not in line for line in self.lines))


if __name__ == "__main__":
    unittest.main()
