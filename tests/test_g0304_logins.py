"""G-0304 PR 4: the sign ins of the helper CLIs live on a private Volume and never in a project's snapshot.

Everything runs on a temporary folder with planted fake files. No `modal`, no account and no real sign in exist here."""
import ast
import hashlib
import io
import os
import re
import signal
import stat
import tarfile
import tempfile
import types
import unittest
from pathlib import Path

from deploy import container, imagecmds, logins, safety, snapshot
from umwayi import blocklist

REPO = Path(__file__).resolve().parent.parent
MODAL = (REPO / "deploy" / "modal_projects.py").read_text(encoding="utf-8")
WEB = (REPO / "deploy" / "modal_web.py").read_text(encoding="utf-8")
DOC = (REPO / "docs" / "modal-deploy.md").read_text(encoding="utf-8")
PLANT = b"planted-fake-login-" + b"q" * 16
PLANT_TEXT = PLANT.decode()


def put(base, rel, data=PLANT):
    path = Path(base) / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return path


def names_in(tar_path):
    with tarfile.open(tar_path) as t:
        return [m.name for m in t.getmembers()]


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.base = Path(self.tmp.name)
        self.mount, self.home, self.store = self.base / "logins", self.base / "home", self.base / "vol"
        self.mount.mkdir()
        self.home.mkdir()


class SnapshotTests(Base):
    def test_the_list_names_each_cli_and_holds_names_only(self):
        self.assertEqual(sorted(snapshot.LOGIN_PATHS), ["agy", "amp", "bedrock", "claude", "codex", "copilot", "cursor", "droid", "grok", "hermes", "kimi", "muse", "opencode", "vibe"])  # G-0548: bedrock
        for path in snapshot.LOGIN_EXCLUDES:
            self.assertTrue(logins.safe_rel(path), path)

    def test_a_path_is_a_login_path_only_when_it_is_one_or_under_one(self):
        for name in ("./.codex", ".codex/auth", "./.codex/a/b", ".config/muse", "./.config/muse/x", ".claude.json",
                     "./.local/share/opencode/y"):
            self.assertTrue(snapshot.is_login_path(name), name)
        for name in (".codexx", ".config/musey", ".config", ".local/share", "root/.codex", "./root/work.txt",
                     ".claude.json.bak"):
            self.assertFalse(snapshot.is_login_path(name), name)

    def test_a_snapshot_never_holds_a_planted_login_file_and_keeps_the_rest(self):
        put(self.home, "root/work.txt", b"work\n")
        for path in snapshot.LOGIN_EXCLUDES:
            put(self.home, path if path.endswith(".json") else path + "/token.json")
            if not path.endswith(".json"):
                put(self.home, path + "/deep/er/file", PLANT)
        put(self.home, ".claude.jsonx", b"not a login path, kept")
        n = snapshot.save(self.home, self.store)
        self.assertEqual(n, 1)
        names = names_in(self.store / "snap-00000001.tar")
        self.assertIn("./root/work.txt", names)
        self.assertEqual([x for x in names if snapshot.is_login_path(x)], [])
        raw = (self.store / "snap-00000001.tar").read_bytes()
        self.assertNotIn(PLANT, raw)

    def test_a_snapshot_written_earlier_that_holds_a_login_file_loses_it_on_restore(self):
        self.store.mkdir()
        tar = self.store / "snap-00000001.tar"
        with tarfile.open(tar, "w") as t:
            for name, data in ((".", None), ("./root", None), ("./root/work.txt", b"work\n"), ("./.codex", None),
                               ("./.codex/auth.json", PLANT), ("./.claude.json", PLANT), ("./.config", None),
                               ("./.config/muse", None), ("./.config/muse/a", PLANT), ("./.config/other", None)):
                info = tarfile.TarInfo(name)
                if data is None:
                    info.type = tarfile.DIRTYPE
                    info.mode = 0o755
                    t.addfile(info)
                else:
                    info.size = len(data)
                    info.mode = 0o600
                    t.addfile(info, io.BytesIO(data))
        (self.store / "snap-00000001.tar.sha256").write_text(hashlib.sha256(tar.read_bytes()).hexdigest() + "\n")
        self.assertEqual(snapshot.restore(self.store, self.home), 1)
        self.assertEqual((self.home / "root" / "work.txt").read_text(), "work\n")
        for path in snapshot.LOGIN_EXCLUDES:
            self.assertFalse((self.home / path).exists(), path)
        self.assertTrue((self.home / ".config" / "other").is_dir())


class InstallTests(Base):
    def test_only_login_folders_are_copied_with_modes_700_and_600_and_the_project_user_owns_them(self):
        put(self.mount, ".codex/auth.json")
        put(self.mount, ".kimi-code/sub/more.json")
        put(self.mount, ".claude.json")
        put(self.mount, "not-a-login/file", PLANT)
        put(self.mount, "root/work.txt", PLANT)
        owned = []
        report = logins.install(self.mount, self.home, (4242, 4343), lambda path, uid, gid: owned.append((path, uid, gid)))
        self.assertEqual(sorted(report["present"]), ["claude", "codex", "kimi"])
        self.assertEqual(sorted(report["absent"]), ["agy", "amp", "bedrock", "copilot", "cursor", "droid", "grok", "hermes", "muse", "opencode", "vibe"])  # G-0548: bedrock
        self.assertEqual(report["refused"], [])
        self.assertFalse((self.home / "not-a-login").exists())
        self.assertFalse((self.home / "root").exists())
        self.assertEqual((self.home / ".codex" / "auth.json").read_bytes(), PLANT)
        for rel in (".codex/auth.json", ".kimi-code/sub/more.json", ".claude.json"):
            self.assertEqual(stat.S_IMODE(os.stat(self.home / rel).st_mode), 0o600, rel)
        for rel in (".codex", ".kimi-code", ".kimi-code/sub"):
            self.assertEqual(stat.S_IMODE(os.stat(self.home / rel).st_mode), 0o700, rel)
        self.assertTrue(owned and all(uid == 4242 and gid == 4343 for _p, uid, gid in owned))
        self.assertIn(str(self.home / ".codex" / "auth.json"), [p for p, _u, _g in owned])

    def test_a_login_folder_under_a_parent_makes_the_parents_mode_700_too(self):
        put(self.mount, ".config/muse/auth.json")
        logins.install(self.mount, self.home, None, lambda *a: None)
        self.assertEqual(stat.S_IMODE(os.stat(self.home / ".config").st_mode), 0o700)
        self.assertEqual(stat.S_IMODE(os.stat(self.home / ".config" / "muse").st_mode), 0o700)

    def test_a_symlink_on_the_volume_is_refused_and_its_target_is_never_copied(self):
        outside = put(self.base, "outside/secret", PLANT)
        put(self.mount, ".codex/auth.json")
        os.symlink(outside, self.mount / ".codex" / "link")
        os.symlink(outside.parent, self.mount / ".kimi-code")
        report = logins.install(self.mount, self.home, None, lambda *a: None)
        self.assertEqual(report["refused"], ["kimi"], "codex copies its auth.json only, so a stray symlink beside it is not read")
        self.assertEqual(report["reasons"], {"kimi": "symlink"})
        self.assertEqual(os.listdir(self.home / ".codex"), ["auth.json"])
        self.assertFalse((self.home / ".kimi-code").exists(), "a refused folder is copied whole or not at all")
        self.assertFalse(logins.present(self.mount)["kimi"], "a symlink does not count as present")

    def test_an_oversize_file_and_too_many_files_are_refused(self):
        put(self.mount, ".vibe/big", b"x" * (logins.MAX_FILE + 1))
        for i in range(logins.MAX_FILES + 1):
            put(self.mount, f".kimi-code/f{i}", b"x")
        put(self.mount, ".config/muse/auth.json", b"fine")
        report = logins.install(self.mount, self.home, None, lambda *a: None)
        self.assertEqual(sorted(report["refused"]), ["kimi", "vibe"])
        self.assertEqual(report["reasons"], {"vibe": "too_big", "kimi": "too_many"})
        self.assertEqual(report["present"], ["muse"])
        self.assertFalse((self.home / ".vibe").exists())
        self.assertFalse((self.home / ".kimi-code").exists())

    def test_exactly_the_caps_are_allowed(self):
        put(self.mount, ".codex/auth.json", b"x" * logins.MAX_FILE)
        for i in range(logins.MAX_FILES):
            put(self.mount, f".kimi-code/f{i}", b"x")
        report = logins.install(self.mount, self.home, None, lambda *a: None)
        self.assertEqual(sorted(report["present"]), ["codex", "kimi"])

    def test_install_clears_a_login_copy_that_was_already_in_the_home(self):
        put(self.home, ".codex/old", PLANT)
        logins.install(self.mount, self.home, None, lambda *a: None)
        self.assertFalse((self.home / ".codex").exists())

    def test_the_report_line_names_clis_and_never_a_file_or_a_value(self):
        put(self.mount, ".codex/auth.json")
        text = logins.line("toy", logins.install(self.mount, self.home, None, lambda *a: None))
        self.assertIn("codex present", text)
        self.assertNotIn("auth.json", text)
        self.assertNotIn(PLANT_TEXT, text)

    def test_the_user_id_format_is_the_one_of_the_accounts_code(self):
        from umwayi import accounts
        self.assertEqual(logins.USER_ID.pattern, accounts._ID_RE.pattern)

    def test_owner_base_takes_a_user_id_and_nothing_else(self):
        uid = "0123456789abcdef"
        self.assertEqual(logins.owner_base(self.mount, uid), str(self.mount / uid))
        for bad in (None, "", "..", "../x", f"../{uid}", uid.upper(), uid[:-1], uid + "0", f"{uid}/x", "/etc", uid + "\n",
                    "0123456789abcdeg", 5, ["x"]):
            self.assertIsNone(logins.owner_base(self.mount, bad), repr(bad))
        self.assertIsNone(logins.owner_base(None, uid))

    def test_owner_base_refuses_a_user_folder_that_is_a_symlink_or_a_file(self):
        uid, other = "0123456789abcdef", "fedcba9876543210"
        os.symlink(self.base, self.mount / uid)
        self.assertIsNone(logins.owner_base(self.mount, uid))
        (self.mount / other).write_text("not a folder")
        self.assertIsNone(logins.owner_base(self.mount, other))

    def test_install_with_no_folder_copies_nothing_and_clears_the_home(self):
        put(self.home, ".codex/old", PLANT)
        report = logins.install(None, self.home, None, lambda *a: None)
        self.assertEqual(report["present"], [])
        self.assertEqual(sorted(report["absent"]), sorted(snapshot.LOGIN_PATHS))
        self.assertFalse((self.home / ".codex").exists())
        self.assertEqual(logins.present(None), {cli: False for cli in snapshot.LOGIN_PATHS})

    def test_safe_rel(self):
        for good in (".codex", ".codex/auth.json", ".config/muse/a/b"):
            self.assertTrue(logins.safe_rel(good), good)
        for bad in ("", "/etc/passwd", "../x", ".codex/../../x", ".codex//x", ".codex/./x", "a\x00b", "a\\b", None, 5):
            self.assertFalse(logins.safe_rel(bad), repr(bad))

    def test_remove_deletes_every_login_path_and_unlinks_a_symlink_without_following_it(self):
        outside = put(self.base, "outside/keep", b"keep")
        put(self.home, ".codex/a")
        put(self.home, ".claude.json")
        put(self.home, "root/work.txt", b"w")
        os.symlink(outside.parent, self.home / ".kimi-code")
        self.assertEqual(logins.remove(self.home), 3)
        self.assertEqual(sorted(p.name for p in self.home.iterdir()), ["root"])
        self.assertEqual(outside.read_bytes(), b"keep", "the target of a symlink is never touched")


class CollectAndWriteBackTests(Base):
    def test_a_refreshed_file_is_collected_and_kept_with_a_rename(self):
        put(self.mount, ".codex/auth.json", b"old")
        put(self.home, ".codex/auth.json", b"new")
        put(self.home, ".codex/brand-new", b"new file")
        put(self.mount, ".codex/same", b"same")
        put(self.home, ".codex/same", b"same")
        changed = logins.collect(self.mount, self.home)
        self.assertEqual(changed, {".codex/auth.json": b"new"}, "a new file and an unchanged file are not collected")
        self.assertEqual(logins.write_back(self.mount, changed), (1, 0))
        self.assertEqual((self.mount / ".codex" / "auth.json").read_bytes(), b"new")
        self.assertEqual([p.name for p in (self.mount / ".codex").iterdir() if p.name.endswith(".tmp")], [])

    def test_write_back_refuses_every_unsafe_or_unlisted_path(self):
        put(self.mount, ".codex/auth.json", b"old")
        put(self.mount, "elsewhere/file", b"old")
        outside = put(self.base, "outside/file", b"old")
        os.symlink(outside.parent, self.mount / ".kimi-code")
        os.symlink(outside, self.mount / ".codex" / "link")
        payload = {
            "../outside/file": b"x",
            ".codex/../../outside/file": b"x",
            str(outside): b"x",
            "/etc/passwd": b"x",
            "elsewhere/file": b"x",  # not a login path
            ".codex/not-there-yet": b"x",  # a new file: only a file that exists is refreshed
            ".kimi-code/file": b"x",  # a symlink on the way
            ".codex/link": b"x",  # the file itself is a symlink
            ".codex/auth.json": "text, not bytes",
        }
        self.assertEqual(logins.write_back(self.mount, payload), (0, len(payload)))
        self.assertEqual(outside.read_bytes(), b"old")
        self.assertEqual((self.mount / "elsewhere" / "file").read_bytes(), b"old")
        self.assertEqual((self.mount / ".codex" / "auth.json").read_bytes(), b"old")

    def test_write_back_refuses_an_oversize_file_and_a_payload_that_is_not_a_dict(self):
        put(self.mount, ".codex/auth.json", b"old")
        self.assertEqual(logins.write_back(self.mount, {".codex/auth.json": b"x" * (logins.MAX_FILE + 1)}), (0, 1))
        self.assertEqual(logins.write_back(self.mount, ["not", "a", "dict"]), (0, 0))
        self.assertEqual((self.mount / ".codex" / "auth.json").read_bytes(), b"old")

    def test_write_back_keeps_at_most_64_files_of_one_folder_per_call(self):
        for i in range(logins.MAX_FILES + 3):
            put(self.mount, f".kimi-code/f{i}", b"old")
        payload = {f".kimi-code/f{i}": b"new" for i in range(logins.MAX_FILES + 3)}
        self.assertEqual(logins.write_back(self.mount, payload), (logins.MAX_FILES, 3))


class SliceTests(Base):
    def setUp(self):
        super().setUp()
        self.owner, self.other = "0123456789abcdef", "fedcba9876543210"
        self.mine = self.mount / self.owner
        self.p = types.SimpleNamespace(id="toy", user="umwayi-toy", home=str(self.home), enabled=True, owner=self.owner)
        self.out, self.users, self.chowned, self.seen = [], set(), [], {}
        self.driver_step = None
        self.status_exit = 0
        put(self.mine, ".codex/auth.json", b"old-token")
        put(self.mine, ".config/muse/auth.json", b"old-muse")

    def fake_run(self, argv, **kw):
        if argv[0] == "useradd":
            self.users.add(argv[-1])
            os.makedirs(self.p.home, exist_ok=True)
            return 0
        if argv[-2:] in (["auth", "status"], ["login", "status"]) or argv[-1] == "usage":
            return self.status_exit
        if "deploy.driver" in argv:
            self.seen["mid_run"] = sorted(
                str(p.relative_to(self.home)) for path in snapshot.LOGIN_EXCLUDES for p in [self.home / path] if p.exists())
            self.seen["modes"] = {rel: stat.S_IMODE(os.stat(self.home / rel).st_mode)
                                  for rel in (".codex/auth.json", ".config/muse/auth.json") if (self.home / rel).exists()}
            (self.home / "root").mkdir(exist_ok=True)
            (self.home / "root" / "work.txt").write_text("work\n")
            if self.driver_step:
                self.driver_step()
            return 0
        return 0

    def slice(self, environ=None, **kw):
        return container.run_slice(
            self.p, 300, self.store, run=self.fake_run, exists=lambda u: u in self.users, environ=environ or {},
            out=self.out.append, which=lambda name: "/usr/bin/" + name, version_of=lambda path: "1.0.0",
            now=lambda: 1000, logins=str(self.mount), owner_of=lambda project: (7, 8),
            chown=lambda path, uid, gid: self.chowned.append((uid, gid)), **kw)

    def logins_in_home(self):
        return [path for path in snapshot.LOGIN_EXCLUDES if (self.home / path).exists()]

    def test_the_sign_ins_are_in_the_home_while_the_slice_runs_and_gone_before_and_after_the_snapshot(self):
        r = self.slice()
        self.assertEqual((r["exit"], r["why"]), (0, None))
        self.assertEqual(self.seen["mid_run"], [".codex", ".config/muse"])
        self.assertEqual(self.seen["modes"], {".codex/auth.json": 0o600, ".config/muse/auth.json": 0o600})
        self.assertIn((7, 8), self.chowned)
        self.assertEqual(self.logins_in_home(), [], "no copy stays in the home")
        self.assertEqual([x for x in names_in(self.store / "snap-00000001.tar") if snapshot.is_login_path(x)], [])
        self.assertIn("./root/work.txt", names_in(self.store / "snap-00000001.tar"))

    def test_a_token_that_a_cli_refreshed_is_kept_on_the_volume_and_no_value_is_printed(self):
        def refresh():
            (self.home / ".codex" / "auth.json").write_bytes(PLANT)
        self.driver_step = refresh
        kept = []
        r = self.slice(save_logins=lambda payload: (kept.append(dict(payload)), (len(payload), 0))[1],
                       logins_commit=lambda: kept.append("commit"))
        self.assertEqual(r["exit"], 0)
        self.assertEqual(kept, [{".codex/auth.json": PLANT}, "commit"])
        self.assertEqual(self.logins_in_home(), [])
        text = "\n".join(self.out)
        self.assertNotIn(PLANT_TEXT, text)
        self.assertNotIn("old-token", text)
        self.assertNotIn("auth.json", text)
        self.assertIn("codex present", text)
        self.assertIn("kimi absent", text)

    def test_without_a_saver_the_refresh_is_written_into_the_mount(self):
        self.driver_step = lambda: (self.home / ".codex" / "auth.json").write_bytes(b"fresh")
        self.slice()
        self.assertEqual((self.mine / ".codex" / "auth.json").read_bytes(), b"fresh")

    def test_a_slice_that_raises_still_leaves_no_login_file_in_the_home(self):
        def boom():
            raise RuntimeError("the driver blew up")
        self.driver_step = boom
        with self.assertRaises(RuntimeError):
            self.slice()
        self.assertEqual(self.logins_in_home(), [])

    def test_an_exit_that_skips_the_normal_end_still_leaves_no_login_file(self):
        def leave():
            raise SystemExit(3)
        self.driver_step = leave
        with self.assertRaises(SystemExit):
            self.slice()
        self.assertEqual(self.logins_in_home(), [])

    def test_a_kill_signal_leaves_no_login_file_and_the_old_handler_comes_back(self):
        before = signal.getsignal(signal.SIGTERM)
        self.driver_step = lambda: os.kill(os.getpid(), signal.SIGTERM)
        with self.assertRaises(SystemExit):
            self.slice()
        self.assertEqual(self.logins_in_home(), [])
        self.assertEqual(signal.getsignal(signal.SIGTERM), before)

    def test_a_refresh_that_cannot_be_kept_is_said_without_a_value_and_the_copies_still_go(self):
        def refresh():
            (self.home / ".codex" / "auth.json").write_bytes(PLANT)

        def failing(payload):
            raise OSError("the Volume is read only")
        self.driver_step = refresh
        r = self.slice(save_logins=failing)
        self.assertEqual(r["exit"], 0)
        self.assertEqual(self.logins_in_home(), [])
        self.assertIn("could not be kept", "\n".join(self.out))
        self.assertNotIn(PLANT_TEXT, "\n".join(self.out))

    def test_a_symlink_on_the_volume_is_refused_and_said_by_cli_name(self):
        outside = put(self.base, "outside/secret", PLANT)
        put(self.mine, ".kimi-code/token")
        os.symlink(outside, self.mine / ".kimi-code" / "link")
        r = self.slice()
        self.assertEqual(r["exit"], 0, "the muse sign in is still there")
        self.assertIn("kimi refused (symlink)", "\n".join(self.out))
        self.assertEqual(self.seen["mid_run"], [".codex", ".config/muse"], "kimi is refused whole; codex and muse copy")

    def test_with_nothing_signed_in_before_or_after_the_install_nothing_starts(self):
        self.status_exit = 1
        r = self.slice()
        self.assertEqual((r["exit"], r["why"]), (3, "no_sign_in_variable"))
        self.assertNotIn("mid_run", self.seen, "the driver never ran")
        self.assertEqual(self.logins_in_home(), [])

    def test_with_no_sign_in_on_the_volume_and_none_by_status_the_early_check_stops_it(self):
        self.status_exit = 1
        for path in ("auth.json",):
            (self.mine / ".codex" / path).unlink()
        (self.mine / ".config" / "muse" / "auth.json").unlink()
        r = self.slice()
        self.assertEqual((r["exit"], r["why"]), (3, "no_sign_in_variable"))
        self.assertEqual(self.store.exists() and snapshot.numbers(self.store), [] if self.store.exists() else False)

    def test_a_slice_for_user_b_never_reads_user_as_folder(self):
        put(self.mount / self.other, ".codex/auth.json", b"A-admin-token")
        put(self.mount / self.other, ".kimi-code/oauth", b"A-kimi-token")
        self.p.owner = "aaaaaaaaaaaaaaaa"
        put(self.mount / self.p.owner, ".config/muse/auth.json", b"B-muse-token")
        touched = []
        real_lstat, real_read = logins._lstat, logins._read
        logins._lstat = lambda path: (touched.append(str(path)), real_lstat(path))[1]
        logins._read = lambda path: (touched.append(str(path)), real_read(path))[1]
        self.addCleanup(setattr, logins, "_lstat", real_lstat)
        self.addCleanup(setattr, logins, "_read", real_read)
        r = self.slice()
        self.assertEqual(r["exit"], 0)
        self.assertEqual(self.seen["mid_run"], [".config/muse"], "only B's own folder reached the home")
        self.assertEqual([t for t in touched if self.other in t or self.owner in t], [], "A's folder is never touched")
        self.assertEqual((self.mount / self.other / ".codex" / "auth.json").read_bytes(), b"A-admin-token")
        text = "\n".join(self.out)
        self.assertNotIn("A-admin-token", text)
        self.assertNotIn("A-kimi-token", text)

    def test_a_refresh_by_user_b_is_kept_in_bs_folder_and_never_in_as(self):
        put(self.mount / self.other, ".codex/auth.json", b"A-token")
        self.p.owner = "aaaaaaaaaaaaaaaa"
        put(self.mount / self.p.owner, ".codex/auth.json", b"B-old")
        self.driver_step = lambda: (self.home / ".codex" / "auth.json").write_bytes(b"B-new")
        self.slice()
        self.assertEqual((self.mount / self.p.owner / ".codex" / "auth.json").read_bytes(), b"B-new")
        self.assertEqual((self.mount / self.other / ".codex" / "auth.json").read_bytes(), b"A-token")

    def test_an_owner_with_no_folder_is_not_signed_in_and_never_gets_the_admins_login_set(self):
        self.status_exit = 1  # the status command of a CLI with no sign in files says no
        self.p.owner = "bbbbbbbbbbbbbbbb"  # no folder on the Volume; the admin's folder (self.owner) has files
        r = self.slice()
        self.assertEqual((r["exit"], r["why"]), (3, "no_sign_in_variable"))
        self.assertNotIn("mid_run", self.seen, "the driver never ran")
        self.assertEqual(self.logins_in_home(), [], "nothing from the admin's folder was copied")
        text = "\n".join(self.out)
        self.assertIn("codex absent", text)
        self.assertIn("muse absent", text)

    def test_a_project_with_no_owner_copies_nothing_from_anyone(self):
        self.p.owner = None
        self.status_exit = 1
        r = self.slice()
        self.assertEqual((r["exit"], r["why"]), (3, "no_sign_in_variable"))
        self.assertEqual(self.logins_in_home(), [])
        self.assertIn("no owner is set", "\n".join(self.out))

    def test_without_a_logins_folder_nothing_changes(self):
        r = container.run_slice(self.p, 300, self.store, run=self.fake_run, exists=lambda u: u in self.users,
                                environ={}, out=self.out.append, which=lambda name: "/usr/bin/" + name,
                                version_of=lambda path: "1.0.0", now=lambda: 1000)
        self.assertEqual(r["exit"], 0)
        self.assertNotIn("login files on the private Volume", "\n".join(self.out))


def function_nodes(text):
    return [n for n in ast.walk(ast.parse(text)) if isinstance(n, ast.FunctionDef)]


class ModalSourceTests(unittest.TestCase):
    def test_the_volume_is_named_in_modal_projects_and_never_in_the_web_app(self):
        self.assertIn('LOGINS_VOLUME = "umwayi-cli-logins"', MODAL)
        self.assertIn("modal.Volume.from_name(LOGINS_VOLUME, create_if_missing=True)", MODAL)
        for text in ("umwayi-cli-logins", "LOGINS", "logins_volume", "/logins"):
            self.assertNotIn(text, WEB, text)

    def test_the_volume_is_mounted_only_in_the_slice_the_saver_and_the_login_shell(self):
        mounted = {}
        for node in function_nodes(MODAL):
            for deco in node.decorator_list:
                text = ast.unparse(deco)
                if "LOGINS" in text:
                    mounted[node.name] = text
        self.assertEqual(sorted(mounted), ["login_shell", "probe_routes_container", "run", "save_logins"])
        self.assertIn("with_mount_options(read_only=True)", mounted["run"], "a slice cannot write the Volume")
        self.assertIn("with_mount_options(read_only=True)", mounted["probe_routes_container"], "the route probe cannot write it")
        for name in ("save_logins", "login_shell"):
            self.assertNotIn("read_only", mounted[name])
        for name in ("probe_container", "set_flag", "shell_project"):
            deco = [ast.unparse(d) for n in function_nodes(MODAL) if n.name == name for d in n.decorator_list]
            self.assertTrue(deco and all("LOGINS" not in d for d in deco), name)

    def test_the_saver_and_the_login_shell_take_no_secret_and_the_saver_returns_counts_only(self):
        for node in function_nodes(MODAL):
            if node.name in ("save_logins", "login_shell"):
                self.assertNotIn("secrets", ast.unparse(node.decorator_list[0]), node.name)
        self.assertIn('return {"written": written, "refused": refused, "reasons": reasons}', MODAL)  # G-0412: plus fixed reason words


# One row per helper command the container knows (container.HELPER_COMMANDS): its login key in snapshot.LOGIN_PATHS, how the
# image installs it, and its status command (None: none, so it is reported `sign_in_unchecked`).
EVERY_CLI = {
    "claude": ("claude", "npm:@anthropic-ai/claude-code", ("auth", "status")),
    "codex": ("codex", "npm:@openai/codex", ("login", "status")),
    "opencode": ("opencode", "download:opencode-linux", None),
    "muse": ("muse", "muse-exception", ("usage",)),  # the one unpinned installer, named in the limits part
    "copilot": ("copilot", "npm:@github/copilot", None),
    "kimi": ("kimi", "npm:@moonshot-ai/kimi-code", None),
    "amp": ("amp", "npm:@sourcegraph/amp", None),
    "droid": ("droid", "download:downloads.factory.ai", None),
    "vibe": ("vibe", "pip:mistral-vibe", None),
    "agy": ("agy", "download:antigravity-public", None),  # its login folder is not known: the whitelist entry is empty
}


def fake_program(folder, name, exit_code, version="1.2.3"):
    """A program that records its arguments, prints a planted key on both streams, and exits with `exit_code`."""
    path = Path(folder) / name
    path.write_text("#!/bin/sh\necho \"%s $*\" >> \"%s/calls.txt\"\nif [ \"$1\" = \"--version\" ]; then echo %s; exit 0; fi\n"
                    "echo %s\necho %s >&2\nexit %d\n" % (name, folder, version, PLANT_TEXT, PLANT_TEXT, exit_code), encoding="utf-8")
    path.chmod(path.stat().st_mode | stat.S_IXUSR)
    return str(path)


class EveryCliTests(Base):
    def setUp(self):
        super().setUp()
        self.bin = self.base / "bin"
        self.bin.mkdir()
        self.p = types.SimpleNamespace(id="toy", user="umwayi-toy", home=str(self.home), enabled=True, owner=None)
        self.seen = []

    def which(self, name):
        found = self.bin / name
        return str(found) if found.exists() else None

    def run_as_self(self, argv, **kw):
        self.seen.append((list(argv), kw))
        argv = argv[4:] if argv[:2] == ["runuser", "-u"] else argv
        import subprocess
        return subprocess.run(argv, check=False, env=kw.get("env"), stdout=kw.get("stdout"), stderr=kw.get("stderr"),
                              stdin=kw.get("stdin"), timeout=kw.get("timeout")).returncode

    def report(self, environ=None):
        return container.signin_report(self.p, environ or {}, self.which, self.run_as_self)

    def test_the_table_covers_exactly_the_helper_commands_of_the_container(self):
        self.assertEqual(sorted(EVERY_CLI), sorted(container.HELPER_COMMANDS))
        for name, (_key, _how, status) in EVERY_CLI.items():
            self.assertEqual(container.STATUS_COMMANDS.get(name), status, name)

    def test_each_cli_has_a_login_folder_in_the_whitelist_and_a_repair_line(self):
        for name, (key, _how, _status) in EVERY_CLI.items():
            self.assertIn(key, snapshot.LOGIN_PATHS, name)
            if name != "agy":
                self.assertTrue(snapshot.LOGIN_PATHS[key], name)
            for path in snapshot.LOGIN_PATHS[key]:
                self.assertTrue(logins.safe_rel(path), path)
            self.assertIn(name, container.SIGNIN_REPAIR, name)

    def test_each_cli_is_installed_by_an_exact_version_or_a_checked_download_or_the_muse_exception(self):
        npm = [f"npm:{constant('HELPER_PACKAGE')}"] + [f"npm:{p}" for p, _v in constant("EXTRA_HELPERS")]
        pip = [f"pip:{p}" for p, _v in constant("EXTRA_PIP")]
        downloads = " ".join(imagecmds.OPENCODE_COMMANDS + imagecmds.DROID_COMMANDS + imagecmds.AGY_COMMANDS)
        for name, (_key, how, _status) in EVERY_CLI.items():
            if how == "muse-exception":
                self.assertEqual(name, "muse")
                self.assertIn(MUSE_EXCEPTION_URL, " ".join(imagecmds.MUSE_COMMANDS))
            elif how.startswith("npm:"):
                self.assertIn(how, npm, name)
            elif how.startswith("pip:"):
                self.assertIn(how, pip, name)
            else:
                self.assertIn(how.split(":", 1)[1].split("-linux")[0], downloads, name)

    def test_a_cli_that_is_not_installed_is_not_reported_and_one_that_is_installed_is_found(self):
        for name in EVERY_CLI:
            with self.subTest(cli=name):
                self.assertFalse(self.report()["installed"])
                fake_program(self.bin, name, 0)
                r = self.report()
                self.assertTrue(r["installed"], name)
                self.assertTrue(any(f"helper {name}:" in line for line in r["lines"]), name)
                self.assertEqual(container.helper_versions(self.which, lambda path: "1.2.3"), {name: "1.2.3"})
                (self.bin / name).unlink()

    def test_signed_in_not_signed_in_or_unchecked_for_each_cli_by_its_own_status_command(self):
        for name, (_key, _how, status) in EVERY_CLI.items():
            for code in (0, 1):
                with self.subTest(cli=name, exit=code):
                    (self.bin / "calls.txt").unlink(missing_ok=True)
                    fake_program(self.bin, name, code)
                    text = "\n".join(self.report({"CLAUDE_CODE_OAUTH_TOKEN": "tok"})["lines"])
                    if status is None:
                        if name in ("kimi", "amp"):  # G-0713d: off by default, so the line says so; it is still installed and sign_in_unchecked
                            self.assertIn(f"helper {name}: installed, off by default (sign_in_unchecked: no status command, and it is not probed), so it sits out.", text)
                        else:
                            self.assertIn(f"helper {name}: installed, sign_in_unchecked", text)
                        self.assertFalse((self.bin / "calls.txt").exists(), "nothing runs for a CLI with no status command")
                    elif code == 0:
                        self.assertIn(f"helper {name}: signed in.", text)
                        self.assertIn(f"{name} {' '.join(status)}", (self.bin / "calls.txt").read_text())
                    else:
                        self.assertIn(f"helper {name}: not signed in (repair:", text)
                    (self.bin / name).unlink()

    def test_a_planted_key_that_a_cli_prints_is_never_echoed_by_the_report_or_the_slice(self):
        for name in EVERY_CLI:
            fake_program(self.bin, name, 1)
        r = self.report({"CLAUDE_CODE_OAUTH_TOKEN": PLANT_TEXT})
        self.assertNotIn(PLANT_TEXT, "\n".join(r["lines"]))
        for _argv, kw in self.seen:
            self.assertEqual(kw["stdout"], __import__("subprocess").DEVNULL)
            self.assertEqual(kw["stderr"], __import__("subprocess").DEVNULL)
        out = []
        container.run_slice(self.p, 300, self.base / "store", run=self.run_as_self, exists=lambda u: True,
                            environ={"CLAUDE_CODE_OAUTH_TOKEN": PLANT_TEXT}, out=out.append, which=self.which,
                            version_of=lambda path: "1.2.3", now=lambda: 1000)
        self.assertNotIn(PLANT_TEXT, "\n".join(out))

    def test_only_claude_gets_the_token_variable_and_the_codex_check_uses_its_status_command_alone(self):
        fake_program(self.bin, "codex", 0)
        self.report({"CLAUDE_CODE_OAUTH_TOKEN": "tok"})
        argv, kw = self.seen[-1]
        self.assertEqual(argv[-3:], [str(self.bin / "codex"), "login", "status"])
        self.assertNotIn("CLAUDE_CODE_OAUTH_TOKEN", kw["env"])


NPM_LINE = re.compile(r"npm install --global (@?[a-z0-9][a-z0-9._/-]*)@(\d+\.\d+\.\d+(?:-[0-9a-z]+)?)")
PIP_LINE = re.compile(r"pip install ([a-z0-9][a-z0-9._-]*)==(\d+\.\d+\.\d+)")
# The one unpinned installer, by the owner's decision of 2026-12-17: Muse Code's launcher follows a moving channel and
# publishes no checksum we can pin. Spelled out here by its URL, so no other URL can ride on the exception.
MUSE_EXCEPTION_URL = "https://dev.meta.ai/install.sh"
DOWNLOAD = re.compile(r"curl -fsSLo (/tmp/[A-Za-z0-9._-]+) (https://[^ ]+) && echo \"([0-9a-f]{64}|[0-9a-f]{128})  (/tmp/[A-Za-z0-9._-]+)\" "
                      r"\| sha(?:256|512)sum -c - && (.+) && rm -f (/tmp/[A-Za-z0-9._-]+)")


HERMES_EXCEPTION_URL = "https://hermes-agent.nousresearch.com/install.sh"  # G-0403: the second named exception (owner's yes 2026-12-21)
GUARDED = re.compile(r"mkdir -p /opt/umwayi-os; \( (.+) \) \|\| \( [^;]+(?:; rm [^;]+)?; echo '[a-z]+ not installed at build' "
                     r">> /opt/umwayi-os/build-info\.txt \); true")


def bad_install(command):
    """None when an image line is an exact version package install or a download checked by sha256 before it is used,
    else the reason it is not."""
    if "latest" in command or re.search(r"\|\s*(ba|z)?sh\b", command) or "wget" in command:
        return "latest, a pipe into a shell, or wget"
    if NPM_LINE.fullmatch(command) or PIP_LINE.fullmatch(command):
        return None
    if command.startswith("mkdir -p /opt/umwayi-os; ( "):  # G-0403: a guarded line (Cursor, Hermes): the chain inside is what is checked
        g = GUARDED.fullmatch(command)
        if g is None:
            return "a guarded line that does not have the guarded shape"
        return bad_install(g.group(1))
    if MUSE_EXCEPTION_URL in command:
        return muse_problem(command)
    if HERMES_EXCEPTION_URL in command:
        return hermes_problem(command)
    if "/opt/bedrock-aider/" in command:  # G-0380: the one hashed pip install (a virtual environment of its own)
        return aider_problem(command)
    m = DOWNLOAD.fullmatch(command)
    if m is None:
        return "neither an exact npm install nor a checked download"
    path, _url, _sha, again, after, gone = m.groups()
    if not (path == again == gone):
        return "the checked file is not the downloaded file"
    if "curl" in after or "sh -c" in after:
        return "the step after the check downloads or shells out again"
    return None


def aider_problem(command):
    """G-0380: Aider is not a download but one `pip install --require-hashes` of a repo file whose sha256 is checked first. Nothing else rides on it:
    no download, no pipe, wheels only, no dependency search, an unprivileged pip in a virtual environment of its own."""
    if "curl" in command or "wget" in command or "npm " in command or re.search(r"\bpip3? install(?! --no-cache-dir)", command.replace("/opt/bedrock-aider/venv/bin/pip", "pip")):
        return "the Aider line downloads something else or installs outside its hashed set"
    for word in ("--require-hashes", "--only-binary=:all:", "--no-deps", "-r /opt/bedrock-aider/requirements.txt", "python3 -m venv /opt/bedrock-aider/venv"):
        if word not in command:
            return f"the Aider line lacks {word}"
    if not re.search(r'echo "[0-9a-f]{64}  /opt/bedrock-aider/requirements\.txt" \| sha256sum -c - && ', command):
        return "the Aider requirements file is not checked against a pinned sha256 before pip reads it"
    if command.index("sha256sum -c -") > command.index("pip install"):
        return "pip runs before the requirements file is checked"
    return None


def muse_problem(command):
    """The exception covers one line, Muse's: its URL is downloaded to a file (never piped), run from that file, and the
    line records the script's sha256 and the installed version in the build info file. Nothing else rides on it."""
    urls = re.findall(r"https?://[^\s\"']+", command)
    if urls != [MUSE_EXCEPTION_URL]:
        return "the Muse exception names more than its one URL"
    if "curl -fsSLo /tmp/muse-install.sh " + MUSE_EXCEPTION_URL not in command or "bash /tmp/muse-install.sh" not in command:
        return "the Muse installer is not downloaded to a file and run from it"
    if "sha256sum /tmp/muse-install.sh >" not in command or "--version" not in command or "build-info.txt" not in command:
        return "the Muse line does not record the script's sha256 and the version"
    if "npm " in command or "pip " in command or "curl" in command.replace("curl -fsSLo /tmp/muse-install.sh", ""):
        return "the Muse exception carries another download"
    # G-0310 point 1: the script is checked against a pinned hash before it runs, and it runs as an unprivileged user
    if not re.search(r'echo "[0-9a-f]{64}  /tmp/muse-install\.sh" \| sha256sum -c - && ', command):
        return "the Muse installer script is not checked against a pinned sha256 before it runs"
    if command.index("sha256sum -c -") > command.index("bash /tmp/muse-install.sh"):
        return "the Muse installer runs before its hash is checked"
    if not re.search(r"runuser -u \w+ -- env [^&]*bash /tmp/muse-install\.sh", command):
        return "the Muse installer runs as root"
    if "MUSE_NO_MODIFY_PATH=1" not in command:
        return "the Muse installer may edit shell profiles"
    return None


def hermes_problem(command):
    """The second exception covers one line, Hermes's: its URL is downloaded to a file (never piped), checked against a pinned
    sha256, run from that file as an unprivileged user with the git checkout pinned to one 40 hex commit and no browser."""
    urls = re.findall(r"https?://[^\s\"']+", command)
    if urls != [HERMES_EXCEPTION_URL]:
        return "the Hermes exception names more than its one URL"
    if "curl -fsSLo /tmp/hermes-install.sh " + HERMES_EXCEPTION_URL not in command or "bash /tmp/hermes-install.sh" not in command:
        return "the Hermes installer is not downloaded to a file and run from it"
    if not re.search(r'echo "[0-9a-f]{64}  /tmp/hermes-install\.sh" \| sha256sum -c - && ', command):
        return "the Hermes installer script is not checked against a pinned sha256 before it runs"
    if command.index("sha256sum -c -") > command.index("bash /tmp/hermes-install.sh"):
        return "the Hermes installer runs before its hash is checked"
    if not re.search(r"runuser -u \w+ -- env [^&]*bash /tmp/hermes-install\.sh", command):
        return "the Hermes installer runs as root"
    if not re.search(r"--commit [0-9a-f]{40}\b", command) or "--skip-browser" not in command:
        return "the Hermes checkout is not pinned to one commit, or the browser is not skipped"
    if "--version" not in command or "build-info.txt" not in command:
        return "the Hermes line does not record the installed version"
    if "npm " in command or "pip " in command or "curl" in command.replace("curl -fsSLo /tmp/hermes-install.sh", ""):
        return "the Hermes exception carries another download"
    return None


def run_command_calls(text):
    """For each `.run_commands(arg)` call in the source: the unparsed argument."""
    return [ast.unparse(n.args[0]) for n in ast.walk(ast.parse(text))
            if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr == "run_commands" and n.args]


def constant(name):
    for node in ast.parse(MODAL).body:
        if isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id == name for t in node.targets):
            return ast.literal_eval(node.value)
    raise AssertionError(name)


class InstallLineTests(unittest.TestCase):
    SHA = "a" * 64

    def test_the_checker_refuses_a_line_that_is_not_pinned_or_not_checked(self):
        good_dl = (f'curl -fsSLo /tmp/f.tgz https://example.test/f.tgz && echo "{self.SHA}  /tmp/f.tgz" | sha256sum -c - '
                   "&& tar -xzf /tmp/f.tgz -C /usr/local/bin && rm -f /tmp/f.tgz")
        self.assertIsNone(bad_install("npm install --global @scope/pkg@1.2.3"))
        self.assertIsNone(bad_install(good_dl))
        for bad in ("curl -fsSL https://example.test/install | sh", "curl -fsSL https://example.test/i | bash",
                    "npm install --global pkg", "npm install --global pkg@latest", "npm install --global pkg@^1.2.3",
                    "npm install --global pkg@1.2", "npm install --global pkg@1.2.3 other@1.0.0",
                    "wget https://example.test/x && tar -xf x",
                    'curl -fsSLo /tmp/f https://example.test/f && tar -xf /tmp/f',
                    f'curl -fsSLo /tmp/f https://example.test/f && tar -xf /tmp/f && echo "{self.SHA}  /tmp/f" | sha256sum -c - && rm -f /tmp/f',
                    f'curl -fsSLo /tmp/f http://example.test/f && echo "{self.SHA}  /tmp/f" | sha256sum -c - && tar -xf /tmp/f && rm -f /tmp/f',
                    f'curl -fsSLo /tmp/f https://example.test/f && echo "{self.SHA}  /tmp/g" | sha256sum -c - && tar -xf /tmp/g && rm -f /tmp/f',
                    f'curl -fsSLo /tmp/f https://example.test/f && echo "{self.SHA}  /tmp/f" | sha256sum -c - && curl https://example.test/z && rm -f /tmp/f',
                    f'curl -fsSLo /tmp/f https://example.test/f && echo "{self.SHA[:-1]}  /tmp/f" | sha256sum -c - && tar -xf /tmp/f && rm -f /tmp/f'):
            self.assertIsNotNone(bad_install(bad), bad)

    def test_every_run_commands_call_in_modal_projects_is_an_exact_npm_install_or_a_listed_checked_download(self):
        calls = run_command_calls(MODAL)
        self.assertGreaterEqual(len(calls), 4)
        allowed = {"_command", "f'npm install --global {HELPER_PACKAGE}@{HELPER_VERSION}'",
                   "f'npm install --global {_package}@{_version}'", "f'pip install {_package}=={_version}'"}
        self.assertEqual([c for c in calls if c not in allowed], [])
        loops = re.findall(r"for _command in imagecmds\.([A-Z_]+):\n\s+_base = _base\.run_commands\(_command\)", MODAL)
        self.assertEqual(loops, ["NODE_COMMANDS"])
        flat = re.sub(r"\s+", " ", MODAL)
        self.assertIn("imagecmds.OPENCODE_COMMANDS + imagecmds.DROID_COMMANDS + imagecmds.AGY_COMMANDS + imagecmds.MUSE_COMMANDS "
                      "+ imagecmds.CURSOR_COMMANDS + imagecmds.HERMES_COMMANDS", flat)
        self.assertNotIn("apt_install(\"nodejs\"", MODAL)

    def test_the_lines_the_image_really_runs_pass_the_checker(self):
        lines = [f"npm install --global {constant('HELPER_PACKAGE')}@{constant('HELPER_VERSION')}"]
        lines += [f"npm install --global {pkg}@{version}" for pkg, version in constant("EXTRA_HELPERS")]
        lines += [f"pip install {pkg}=={version}" for pkg, version in constant("EXTRA_PIP")]
        lines += list(imagecmds.NODE_COMMANDS) + list(imagecmds.OPENCODE_COMMANDS) + list(imagecmds.DROID_COMMANDS)
        lines += list(imagecmds.AGY_COMMANDS) + list(imagecmds.MUSE_COMMANDS)
        lines += list(imagecmds.CURSOR_COMMANDS) + list(imagecmds.HERMES_COMMANDS)  # G-0403
        lines += list(imagecmds.AWSCLI_COMMANDS)  # G-0548
        self.assertEqual(len(lines), 16)  # G-0689d: Gemini CLI is the sixteenth install line
        for line in lines:
            self.assertIsNone(bad_install(line), line)
        self.assertEqual(sorted(p for p, _v in constant("EXTRA_HELPERS")),
                         ["@github/copilot", "@google/gemini-cli", "@moonshot-ai/kimi-code", "@openai/codex", "@sourcegraph/amp", "@xai-official/grok"])
        self.assertEqual(constant("EXTRA_PIP"), (("mistral-vibe", "3.2.4"),))

    def test_the_muse_exception_is_exactly_one_named_line_and_nothing_else_may_use_it(self):
        self.assertEqual(len(imagecmds.MUSE_COMMANDS), 1)
        self.assertEqual(imagecmds.MUSE_INSTALLER_URL, MUSE_EXCEPTION_URL)
        urls = [u for line in imagecmds.OPENCODE_COMMANDS + imagecmds.DROID_COMMANDS + imagecmds.AGY_COMMANDS
                + imagecmds.NODE_COMMANDS for u in re.findall(r"https?://\S+", line)]
        self.assertNotIn(MUSE_EXCEPTION_URL, urls)
        piped = "curl -fsSL " + MUSE_EXCEPTION_URL + " | bash"
        self.assertIsNotNone(bad_install(piped), "a pipe into a shell stays refused, even for the named URL")
        self.assertIsNotNone(bad_install(piped.replace("| bash", "| sh")))
        riders = (imagecmds.MUSE_COMMANDS[0] + " && curl -fsSLo /tmp/x https://example.test/x",
                  imagecmds.MUSE_COMMANDS[0] + " && npm install --global pkg@1.2.3",
                  imagecmds.MUSE_COMMANDS[0].replace("sha256sum /tmp/muse-install.sh >", "echo >"),
                  imagecmds.MUSE_COMMANDS[0].replace("bash /tmp/muse-install.sh", "true"))
        for line in riders:
            self.assertIsNotNone(bad_install(line), line)
        self.assertIn("/opt/umwayi-os/build-info.txt", imagecmds.MUSE_COMMANDS[0])
        self.assertIsNotNone(bad_install("curl -fsSLo /tmp/y https://example.test/other.sh && bash /tmp/y"),
                             "any other unpinned installer is refused")

    def test_the_versions_and_checksums_in_the_download_lines_belong_together(self):
        for sha in (imagecmds.NODE_SHA256, imagecmds.OPENCODE_SHA256, imagecmds.DROID_SHA256, imagecmds.CURSOR_SHA256):
            self.assertRegex(sha, r"^[0-9a-f]{64}$")
        self.assertRegex(imagecmds.AGY_SHA512, r"^[0-9a-f]{128}$")
        self.assertIn(f"v{imagecmds.NODE_VERSION}/", imagecmds.NODE_URL)
        self.assertIn(imagecmds.NODE_VERSION, imagecmds.NODE_FILE)
        self.assertIn(f"v{imagecmds.OPENCODE_VERSION}/", imagecmds.OPENCODE_URL)
        self.assertIn(f"/releases/{imagecmds.DROID_VERSION}/", imagecmds.DROID_URL)
        self.assertIn(f"/{imagecmds.AGY_VERSION}-", imagecmds.AGY_URL)
        self.assertIn(f"/lab/{imagecmds.CURSOR_VERSION}/", imagecmds.CURSOR_URL)  # G-0403
        self.assertIn(imagecmds.CURSOR_SHA256 + "  /tmp/" + imagecmds.CURSOR_FILE, imagecmds.CURSOR_COMMANDS[0])
        self.assertGreaterEqual(tuple(int(x) for x in imagecmds.NODE_VERSION.split(".")), (24, 15, 0),
                                "Kimi Code needs Node 24.15 or later")
        self.assertIn(imagecmds.NODE_SHA256, imagecmds.NODE_COMMANDS[0])
        self.assertIn(imagecmds.OPENCODE_SHA256, imagecmds.OPENCODE_COMMANDS[0])
        self.assertIn(imagecmds.DROID_SHA256 + "  /tmp/droid", imagecmds.DROID_COMMANDS[0])
        self.assertIn("sha512sum -c -", imagecmds.AGY_COMMANDS[0])

    def test_hermes_is_the_second_named_exception_and_kiro_and_gemini_are_not_in_the_image(self):
        self.assertEqual(len(imagecmds.HERMES_COMMANDS), 1)
        self.assertEqual(imagecmds.HERMES_INSTALLER_URL, HERMES_EXCEPTION_URL)
        image = [f"{p}@{v}" for p, v in constant("EXTRA_HELPERS")] + [f"{p}=={v}" for p, v in constant("EXTRA_PIP")]
        image += list(imagecmds.NODE_COMMANDS + imagecmds.OPENCODE_COMMANDS + imagecmds.DROID_COMMANDS
                      + imagecmds.AGY_COMMANDS + imagecmds.MUSE_COMMANDS + imagecmds.CURSOR_COMMANDS)
        lower = " ".join(image).lower()
        for word in ("hermes", "kiro"):  # G-0689d: "gemini" left this list, Gemini CLI is in the image now (tests/test_g0689d_open_source_gemini.py)
            self.assertNotIn(word, lower, word)
        self.assertNotIn("kiro", " ".join(imagecmds.HERMES_COMMANDS).lower())
        for name in ("kiro-cli", "gemini", "hermes"):
            self.assertNotIn(name, container.HELPER_COMMANDS)
        riders = (imagecmds.HERMES_COMMANDS[0].replace("runuser -u hermesinst -- ", ""),
                  imagecmds.HERMES_COMMANDS[0].replace("--skip-browser", ""),
                  imagecmds.HERMES_COMMANDS[0].replace("sha256sum -c -", "cat"))
        for line in riders:
            self.assertIsNotNone(bad_install(line), line)
        self.assertIn("Hermes Agent", DOC)
        self.assertIn("second named exception", DOC)
        self.assertIn("Kiro CLI", DOC)
        self.assertIn("Gemini CLI", DOC)

    def test_muse_code_is_the_named_exception_and_the_doc_says_why(self):
        self.assertIn("moving channel", DOC)
        self.assertIn("unpinned by the owner's decision 2026-12-17", DOC)
        self.assertIn(MUSE_EXCEPTION_URL, DOC)


class PushGuardTests(unittest.TestCase):
    """The push guards read the owner's blocklist (the Secret `umwayi-blocklist`): there is no built in list. So a staged
    path under a login folder is refused only when its name is on that list. This pins both facts."""
    TIP = "a" * 40
    BASE = "b" * 40

    def git_diff_naming(self, path):
        text = f"msg\ndiff --git a/{path} b/{path}\n+++ b/{path}\n+x\n"
        return lambda args, cwd=None: (0, text)

    def test_with_the_login_folder_names_on_the_blocklist_both_guards_refuse_a_staged_login_path(self):
        env = {"UMWAYI_BLOCKLIST": "\n".join(snapshot.LOGIN_EXCLUDES)}
        for path in snapshot.LOGIN_EXCLUDES:
            staged = path if path.endswith(".json") else path + "/auth.json"
            code = safety.prepush("project", [f"refs/heads/x {self.TIP} refs/heads/x {self.BASE}"], env,
                                  git=self.git_diff_naming(staged), out=lambda *_: None)
            self.assertEqual(code, 1, path)
            word, found = blocklist.refusal("/tmp/x", self.TIP, lambda argv: (0, f"+++ b/{staged}\n".encode()), env)
            self.assertEqual(word, blocklist.BLOCKED, path)
            self.assertGreaterEqual(found, 1, path)

    def test_without_those_names_on_the_list_a_login_path_is_not_refused_so_the_owner_adds_them(self):
        env = {"UMWAYI_BLOCKLIST": "some-client-name"}
        code = safety.prepush("project", [f"refs/heads/x {self.TIP} refs/heads/x {self.BASE}"], env,
                              git=self.git_diff_naming(".codex/auth.json"), out=lambda *_: None)
        self.assertEqual(code, 0)
        self.assertIn("login folder names", DOC)


class ProjectOwnerTests(unittest.TestCase):
    RAW = {"id": "toy", "kind": "self", "repo": "https://github.com/example-org/toy", "branch_prefix": "umwayi/",
           "volume": "umwayi-project-toy", "queue_file": "queue.md", "daily_cap_uu": 10, "schedule": "0 */6 * * *",
           "enabled": False}

    def test_owner_is_optional_and_must_be_a_user_id(self):
        from deploy import projects as pj
        self.assertIsNone(pj._one(0, dict(self.RAW)).owner)
        self.assertIsNone(pj._one(0, dict(self.RAW, owner=None)).owner)
        self.assertEqual(pj._one(0, dict(self.RAW, owner="0123456789abcdef")).owner, "0123456789abcdef")
        for bad in ("", "admin", "../0123456789abcde", "0123456789ABCDEF", "0123456789abcde", 12345, ["x"]):
            with self.assertRaises(pj.ProjectsError, msg=repr(bad)):
                pj._one(0, dict(self.RAW, owner=bad))

    def test_the_shipped_projects_file_still_loads(self):
        from deploy import projects as pj
        self.assertTrue(pj.load())


class DocTests(unittest.TestCase):
    def test_the_docs_name_the_private_volume_the_steps_and_the_revoke(self):
        for text in ("umwayi-cli-logins", "login_shell", "modal volume create umwayi-cli-logins",
                     "modal volume rm", "export HOME=/logins/<your user id>", "alone", "per user", "left for later"):
            self.assertIn(text, DOC, text)

    def test_the_snapshot_option_is_gone(self):
        low = " ".join(DOC.lower().split())
        for phrase in ("let the snapshot keep", "snapshot keeps the sign in", "snapshot keep it"):
            self.assertNotIn(phrase, low, phrase)
        limits = (REPO / "docs-parts" / "known-limits" / "G-0304-deploy.md").read_text(encoding="utf-8").lower()
        self.assertNotIn("let the snapshot keep", limits)


if __name__ == "__main__":
    unittest.main()
