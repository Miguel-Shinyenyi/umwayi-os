"""Q-0806: the admin sees umwayi-os itself as a live, interactive self building project.

Planted temp roots, the real FileStore, the real accountadmin check. The self root is a fake work folder built here
(fake queue rows, one private looking row, one fake goal, a fake tree). Nothing reads a real root. Token shaped values
are built from pieces, never written as literals.
"""
import json
import os
import stat
import tempfile
import unittest
from pathlib import Path

from deploy import accountwire as wire
from deploy import selfstate
from umwayi import accountroutes as routes
from umwayi import accounts
from umwayi import goaltree
from umwayi import selfview
from umwayi import taskqueue
from tests.test_muse_try_08_routes import NOW, call, make_ctx

PRIVATE = "PRIVATE-NOTE the owner only"
OWNER_WORDS = ("approve", "merged", "stop", "run", "answer", "seal", "merge")


def plant_root(testcase, extras=None):
    tmp = tempfile.TemporaryDirectory(prefix="umwayi-selfroot-")
    testcase.addCleanup(tmp.cleanup)
    work = Path(tmp.name)
    rows = [
        (1, "task", "Build the first piece", "open", "Do it small.", "", ""),
        (2, "task", PRIVATE, "open", "a private recommendation", "", ""),
        (3, "decision", "An answered one", "answered", "x", "yes", "2026-12-01"),
    ]
    text = taskqueue.TEMPLATE + "".join(
        "| " + " | ".join(["Q-%04d" % n, kind, title, status, rec, ans, when]) + " |\n"
        for n, kind, title, status, rec, ans, when in rows
    )
    (work / "queue.md").write_text(text, encoding="utf-8")
    (work / "main-goal.md").write_text("Make the average person an agentic engineer.\nMore lines.\n", encoding="utf-8")
    tree = goaltree.new_tree("umwayi", "Self tree", "Aim text here.", ["umwayi/pack/"], "2026-12-17")
    tree = goaltree.add_child(tree, "1", "First", "Aim one.", ["umwayi/pack/"],
                              checks=["Check one can be answered pass or fail."])
    goaltree.write(work, tree)
    (work / ".umwayi").mkdir(exist_ok=True)
    (work / ".umwayi" / "selfview-extra.json").write_text(
        json.dumps(extras if extras is not None else {
            "driver": "running", "calls_today": 51, "calls_limit": 60,
            "prs": [{"n": 489, "title": "A regression test", "state": "open"}],
            "budget_lines": ["Budget for the day"],
        }),
        encoding="utf-8",
    )
    return work


def make_self_ctx(testcase, work=None, state=None):
    ctx, store, admin, user, other = make_ctx(testcase)
    ctx.admin = None  # the real accountadmin check, not the fake
    ctx.self_root = str(work) if work is not None else None
    ctx.self_state = str(state) if state is not None else None
    ctx.queued = []

    def adder(title):
        ctx.queued.append(title)
        return "Q-0999"

    ctx.self_queue_add = adder
    return ctx, store, admin, user, other


GET_ROUTES = ("/api/self/state", "/api/self/board", "/api/self/mindmap", "/api/self/chat")


class AdminSeesItTests(unittest.TestCase):
    def test_the_admin_sees_the_live_state_with_private_items(self):
        work = plant_root(self)
        ctx, store, admin, user, other = make_self_ctx(self, work)
        status, _h, body, data = call(ctx, "GET", "/api/self/state", admin["id"])
        self.assertEqual(status, 200)
        self.assertEqual(data["self"]["mode"], "live")
        self.assertEqual(data["self"]["driver"], "running")
        self.assertEqual((data["self"]["calls_today"], data["self"]["calls_limit"]), (51, 60))
        self.assertEqual(data["self"]["prs"][0]["n"], 489)
        titles = [row["title"] for row in data["self"]["queue"]]
        self.assertIn(PRIVATE, titles)
        self.assertIn("Make the average person", data["self"]["goal"])

    def test_the_board_and_the_mind_map_are_the_project_read_models_of_the_self_root(self):
        work = plant_root(self)
        ctx, store, admin, user, other = make_self_ctx(self, work)
        status, _h, _b, board = call(ctx, "GET", "/api/self/board", admin["id"])
        self.assertEqual(status, 200)
        self.assertEqual(board["project"], selfview.SELF_NAME)
        self.assertIn("steps", board)
        self.assertTrue(any(task["state"] == "queued" for task in board["tasks"]))
        status, _h, _b, mind = call(ctx, "GET", "/api/self/mindmap", admin["id"])
        self.assertEqual(status, 200)
        self.assertEqual(mind["modules"][0]["name"], "umwayi")
        self.assertTrue(mind["modules"][0]["nodes"])


class OnlyTheAdminTests(unittest.TestCase):
    def test_a_normal_user_gets_the_fixed_refusal_on_every_route(self):
        work = plant_root(self)
        ctx, store, admin, user, other = make_self_ctx(self, work)
        for who in (user, other):
            for path in GET_ROUTES:
                status, _h, body, data = call(ctx, "GET", path, who["id"])
                self.assertEqual((status, data["error"]), (403, accounts.REFUSED), path)
                self.assertNotIn(PRIVATE.encode(), body)
            for path, payload in (("/api/self/queue", {"title": "x"}), ("/api/self/chat", {"text": "hi"})):
                status, _h, body, data = call(ctx, "POST", path, who["id"], body=payload)
                self.assertEqual((status, data["error"]), (403, accounts.REFUSED), path)
        self.assertEqual(ctx.queued, [])

    def test_no_session_is_a_401(self):
        ctx, store, admin, user, other = make_self_ctx(self, plant_root(self))
        self.assertEqual(call(ctx, "GET", "/api/self/state")[0], 401)

    def test_a_user_learns_nothing_about_whether_it_is_connected(self):
        ctx, store, admin, user, other = make_self_ctx(self)  # not connected
        self.assertEqual(call(ctx, "GET", "/api/self/state", user["id"])[0], 403)
        status, _h, _b, data = call(ctx, "GET", "/api/self/state", admin["id"])
        self.assertEqual((status, data["error"]), (404, selfview.NOT_CONNECTED))

    def test_private_rows_reach_only_the_admin(self):
        work = plant_root(self)
        ctx, store, admin, user, other = make_self_ctx(self, work)
        seen = []
        for who in (admin, user, other):
            for path in GET_ROUTES:
                seen.append((who is admin, PRIVATE.encode() in call(ctx, "GET", path, who["id"])[2]))
        self.assertTrue(any(flag for is_admin, flag in seen if is_admin))
        self.assertFalse(any(flag for is_admin, flag in seen if not is_admin))

    def test_it_is_in_nobodys_project_list(self):
        work = plant_root(self)
        ctx, store, admin, user, other = make_self_ctx(self, work)
        for who in (admin, user, other):
            _s, _h, body, data = call(ctx, "GET", "/api/projects", who["id"])
            self.assertNotIn(selfview.SELF_NAME.encode(), body)
            self.assertNotIn(selfview.SELF_PID.encode(), body)
        _s, _h, body, _d = call(ctx, "GET", "/api/admin/projects", admin["id"])
        self.assertNotIn(selfview.SELF_NAME.encode(), body)
        self.assertNotIn(selfview.SELF_PID.encode(), body)


class AuditTests(unittest.TestCase):
    def test_every_admin_call_is_one_audit_entry_and_a_refused_call_is_none(self):
        work = plant_root(self)
        ctx, store, admin, user, other = make_self_ctx(self, work)
        before = len(accounts.audit_for(store, {"id": admin["id"]}))
        call(ctx, "GET", "/api/self/state", admin["id"])
        call(ctx, "GET", "/api/self/board", admin["id"])
        call(ctx, "POST", "/api/self/queue", admin["id"], body={"title": "Do a thing"})
        call(ctx, "POST", "/api/self/chat", admin["id"], body={"text": "hello"})
        call(ctx, "GET", "/api/self/chat", admin["id"])
        call(ctx, "GET", "/api/self/state", user["id"])  # refused: no entry
        entries = accounts.audit_for(store, {"id": admin["id"]})
        mine = [e for e in entries if e["what"] == "self_view"]
        self.assertEqual(len(entries) - before, 5)
        self.assertEqual(len(mine), 5)
        self.assertEqual(accounts.audit_for(store, {"id": user["id"]}), [])


class QueueAddTests(unittest.TestCase):
    def test_a_task_goes_through_the_queue_add_function(self):
        ctx, store, admin, user, other = make_self_ctx(self, plant_root(self))
        status, _h, _b, data = call(ctx, "POST", "/api/self/queue", admin["id"], body={"title": "  Add the thing  "})
        self.assertEqual(status, 200)
        self.assertEqual(data["task"]["result"], "Q-0999")
        self.assertEqual(ctx.queued, ["Add the thing"])

    def test_bad_titles_are_refused_and_nothing_is_queued(self):
        ctx, store, admin, user, other = make_self_ctx(self, plant_root(self))
        secret = "sk-" + "a1b2c3d4" * 3
        for title in ("", "   ", "a|b", "x" * 201, "line\nbreak", "bell\x07", 5, secret):
            status, _h, _b, _d = call(ctx, "POST", "/api/self/queue", admin["id"], body={"title": title})
            self.assertIn(status, (400, 403), repr(title))
        self.assertEqual(ctx.queued, [])

    def test_a_failing_add_is_a_fixed_refusal(self):
        ctx, store, admin, user, other = make_self_ctx(self, plant_root(self))

        def boom(title):
            raise RuntimeError("queue command failed with details")

        ctx.self_queue_add = boom
        status, _h, body, data = call(ctx, "POST", "/api/self/queue", admin["id"], body={"title": "fine"})
        self.assertEqual((status, data["error"]), (403, accounts.REFUSED))
        self.assertNotIn(b"details", body)

    def test_without_an_adder_it_says_not_connected(self):
        ctx, store, admin, user, other = make_self_ctx(self, plant_root(self))
        ctx.self_queue_add = None
        status, _h, _b, data = call(ctx, "POST", "/api/self/queue", admin["id"], body={"title": "fine"})
        self.assertEqual((status, data["error"]), (404, selfview.NOT_CONNECTED))

    def test_the_csrf_rules_apply_to_the_self_posts(self):
        ctx, store, admin, user, other = make_self_ctx(self, plant_root(self))
        status, _h, _b, _d = call(ctx, "POST", "/api/self/queue", admin["id"], body={"title": "fine"},
                                  headers={"Origin": "https://evil.example"})
        self.assertEqual(status, 403)
        status, _h, _b, _d = call(ctx, "POST", "/api/self/queue", admin["id"], body={"title": "fine"},
                                  headers={"Content-Type": "text/plain"})
        self.assertEqual(status, 415)
        self.assertEqual(ctx.queued, [])


class ChatTests(unittest.TestCase):
    def test_a_message_gets_a_stored_panel_reply_and_the_goal_is_never_changed(self):
        work = plant_root(self)
        ctx, store, admin, user, other = make_self_ctx(self, work)
        seen = []

        def panel(context):
            seen.append(context)
            return {"text": "panel says hi", "goal": "A NEW GOAL THE PAGE MUST IGNORE"}

        ctx.panel_reply = panel
        status, _h, _b, data = call(ctx, "POST", "/api/self/chat", admin["id"], body={"text": "Where are we?"})
        self.assertEqual(status, 200)
        self.assertEqual(data["messages"][0]["text"], "panel says hi")
        self.assertEqual(seen[0]["project"], selfview.SELF_NAME)
        self.assertEqual(seen[0]["recent"][-1]["text"], "Where are we?")
        self.assertIn("Make the average person", seen[0]["goal"])
        self.assertIn("Make the average person", (work / "main-goal.md").read_text(encoding="utf-8"))
        self.assertNotIn("NEW GOAL", (work / "main-goal.md").read_text(encoding="utf-8"))
        status, _h, _b, hist = call(ctx, "GET", "/api/self/chat", admin["id"])
        self.assertEqual([m["role"] for m in hist["messages"]], ["user", "panel"])
        status, _h, _b, state = call(ctx, "GET", "/api/self/state", admin["id"])
        self.assertEqual(len(state["self"]["chat"]), 2)

    def test_a_secret_shaped_message_is_refused_and_not_stored(self):
        ctx, store, admin, user, other = make_self_ctx(self, plant_root(self))
        status, _h, _b, _d = call(ctx, "POST", "/api/self/chat", admin["id"], body={"text": "key sk-" + "a1b2c3d4" * 3})
        self.assertEqual(status, 400)
        self.assertEqual(call(ctx, "GET", "/api/self/chat", admin["id"])[3]["messages"], [])

    def test_a_free_route_helper_never_receives_the_text(self):
        ctx, store, admin, user, other = make_self_ctx(self, plant_root(self))
        asked = []
        ctx.panel_reply = wire.make_panel_reply(lambda agent, prompt: asked.append((agent, prompt)) or "x", ["muse"],
                                                may_read=lambda name: False)
        status, _h, _b, data = call(ctx, "POST", "/api/self/chat", admin["id"], body={"text": "private words"})
        self.assertEqual(status, 200)
        self.assertEqual(asked, [])
        self.assertEqual(data["messages"][0]["text"], wire.NO_SAFE_HELPER_LINE)

    def test_a_failing_panel_is_the_fixed_system_line(self):
        ctx, store, admin, user, other = make_self_ctx(self, plant_root(self))

        def boom(context):
            raise RuntimeError("secret detail")

        ctx.panel_reply = boom
        status, _h, body, data = call(ctx, "POST", "/api/self/chat", admin["id"], body={"text": "hello"})
        self.assertEqual(status, 200)
        self.assertEqual(data["messages"][0]["role"], "system")
        self.assertNotIn(b"secret detail", body)


class PublishedStateTests(unittest.TestCase):
    def publish(self, work, out_dir, now=NOW):
        bundle = selfstate.collect(work, str(work / "home"), {}, now, "2026-12-17")
        self.assertTrue(selfstate.write_state(out_dir, bundle))
        return Path(out_dir) / selfstate.STATE_FILE

    def test_the_publisher_writes_one_atomic_private_file_the_page_reads(self):
        work = plant_root(self)
        out = tempfile.mkdtemp(prefix="umwayi-selfout-")
        self.addCleanup(lambda: __import__("shutil").rmtree(out, ignore_errors=True))
        path = self.publish(work, out)
        self.assertEqual(stat.S_IMODE(os.stat(path).st_mode), 0o600)
        self.assertEqual(sorted(os.listdir(out)), [selfstate.STATE_FILE])  # no temporary file is left
        ctx, store, admin, user, other = make_self_ctx(self, None, path)
        status, _h, _b, data = call(ctx, "GET", "/api/self/state", admin["id"], now=NOW + 5)
        self.assertEqual(status, 200)
        self.assertEqual(data["self"]["mode"], "published")
        self.assertEqual((data["self"]["running"], data["self"]["age_s"]), (True, 5))
        self.assertEqual(data["self"]["prs"], selfstate.GH_MISSING)
        self.assertIn(PRIVATE, [row["title"] for row in data["self"]["queue"]])
        self.assertEqual(call(ctx, "GET", "/api/self/board", admin["id"], now=NOW + 5)[0], 200)
        self.assertEqual(call(ctx, "GET", "/api/self/mindmap", admin["id"], now=NOW + 5)[0], 200)

    def test_an_old_file_reads_as_not_running_with_its_age_and_keeps_the_data(self):
        work = plant_root(self)
        out = tempfile.mkdtemp(prefix="umwayi-selfout-")
        self.addCleanup(lambda: __import__("shutil").rmtree(out, ignore_errors=True))
        path = self.publish(work, out)
        ctx, store, admin, user, other = make_self_ctx(self, None, path)
        status, _h, _b, data = call(ctx, "GET", "/api/self/state", admin["id"], now=NOW + 500)
        self.assertEqual(status, 200)
        self.assertEqual((data["self"]["running"], data["self"]["age_s"]), (False, 500))
        self.assertEqual(data["self"]["message"], selfview.NOT_RUNNING)
        self.assertTrue(data["self"]["queue"])

    def test_a_corrupt_or_odd_file_never_crashes_and_reads_as_not_running(self):
        for content in (b"", b"not json", b"[1,2]", b'{"written": "x"}', b'{"written": 1}',
                        b'{"written": 1, "state": {}, "board": {"tasks": 5}, "mindmap": {"modules": []}}', b"\xff\xfe"):
            tmp = tempfile.mkdtemp(prefix="umwayi-selfout-")
            self.addCleanup(lambda t=tmp: __import__("shutil").rmtree(t, ignore_errors=True))
            path = Path(tmp) / selfstate.STATE_FILE
            path.write_bytes(content)
            ctx, store, admin, user, other = make_self_ctx(self, None, path)
            status, _h, _b, data = call(ctx, "GET", "/api/self/state", admin["id"])
            self.assertEqual(status, 200, content)
            self.assertEqual(data["self"]["running"], False)
            self.assertEqual(data["self"]["message"], selfview.UNREADABLE)
            self.assertEqual(call(ctx, "GET", "/api/self/board", admin["id"])[0], 503)

    def test_a_huge_queue_is_cut_to_fit_the_size_cap(self):
        work = plant_root(self)
        rows = "".join("| Q-%04d | task | %s | open | %s |  |  |\n" % (n, "t" * 150, "r" * 500) for n in range(10, 3000))
        (work / "queue.md").write_text((work / "queue.md").read_text(encoding="utf-8") + rows, encoding="utf-8")
        out = tempfile.mkdtemp(prefix="umwayi-selfout-")
        self.addCleanup(lambda: __import__("shutil").rmtree(out, ignore_errors=True))
        path = self.publish(work, out)
        self.assertLessEqual(os.path.getsize(path), selfstate.MAX_BYTES)
        self.assertIsInstance(json.loads(path.read_text(encoding="utf-8")), dict)

    def test_an_unwritable_folder_is_a_false_not_a_crash(self):
        work = plant_root(self)
        bundle = selfstate.collect(work, str(work), {}, NOW, "2026-12-17")
        blocker = Path(tempfile.mkdtemp(prefix="umwayi-selfout-")) / "file"
        blocker.write_text("x", encoding="utf-8")
        self.assertFalse(selfstate.write_state(str(blocker / "sub"), bundle))

    def test_the_pull_request_list_comes_from_a_provider_and_a_failure_is_the_fixed_line(self):
        self.assertEqual(selfstate._prs(None), selfstate.GH_MISSING)
        found = selfstate._prs(lambda: [{"number": 7, "title": "T", "state": "OPEN"}, "junk"])
        self.assertEqual(found, [{"n": 7, "title": "T", "state": "open"}])

        def bad():
            raise OSError("no gh")

        self.assertEqual(selfstate._prs(bad), selfstate.GH_MISSING)
        self.assertEqual(selfstate._prs(lambda: "text"), selfstate.GH_MISSING)

    def test_the_publisher_file_starts_no_program_and_names_no_token(self):
        code = Path(selfstate.__file__).read_text(encoding="utf-8")
        self.assertNotIn("subprocess", code)
        self.assertNotIn("GH_TOKEN", code)


class InboxTests(unittest.TestCase):
    def make(self):
        work = plant_root(self)
        out = tempfile.mkdtemp(prefix="umwayi-selfout-")
        self.addCleanup(lambda: __import__("shutil").rmtree(out, ignore_errors=True))
        return work, out

    def test_the_web_side_appends_and_the_publisher_runs_the_queue_add(self):
        work, out = self.make()
        self.assertEqual(selfstate.append_inbox(out, "First task", NOW), "waiting")
        self.assertEqual(selfstate.append_inbox(out, "Second task", NOW), "waiting")
        ran = []
        results = selfstate.process_inbox(out, work, lambda title, workdir=None: ran.append((title, workdir)) or "Q-0100")
        self.assertEqual(results, [{"title": "First task", "result": "Q-0100"}, {"title": "Second task", "result": "Q-0100"}])
        self.assertEqual(ran, [("First task", str(work)), ("Second task", str(work))])
        self.assertEqual(os.listdir(out), [])

    def test_a_bad_line_and_a_failing_add_are_results_and_never_a_crash(self):
        work, out = self.make()
        Path(out, selfstate.INBOX_FILE).write_text(
            "garbage\n" + json.dumps({"title": "a|b"}) + "\n" + json.dumps({"title": "ok title"}) + "\n", encoding="utf-8")

        def boom(title, workdir=None):
            raise RuntimeError("no")

        results = selfstate.process_inbox(out, work, boom)
        self.assertEqual([r["result"] for r in results], ["refused", "refused", "failed"])

    def test_the_web_side_refuses_a_bad_title_a_link_and_a_full_inbox(self):
        work, out = self.make()
        with self.assertRaises(accounts.AccountsError):
            selfstate.append_inbox(out, "a|b", NOW)
        Path(out, selfstate.INBOX_FILE).write_bytes(b"x" * selfstate.MAX_INBOX_BYTES)
        with self.assertRaises(OSError):
            selfstate.append_inbox(out, "fine", NOW)
        os.unlink(Path(out, selfstate.INBOX_FILE))
        target = Path(out, "elsewhere")
        target.write_text("", encoding="utf-8")
        os.symlink(target, Path(out, selfstate.INBOX_FILE))
        with self.assertRaises(OSError):
            selfstate.append_inbox(out, "fine", NOW)
        self.assertEqual(target.read_text(encoding="utf-8"), "")
        self.assertEqual(selfstate.process_inbox(out, work), [])

    def test_only_ten_run_per_tick_and_the_rest_wait_in_order(self):
        work, out = self.make()
        for n in range(13):
            selfstate.append_inbox(out, "task %02d" % n, NOW)
        ran = []
        selfstate.process_inbox(out, work, lambda title, workdir=None: ran.append(title) or "Q-1")
        self.assertEqual(len(ran), selfstate.PER_TICK)
        again = []
        selfstate.process_inbox(out, work, lambda title, workdir=None: again.append(title) or "Q-1")
        self.assertEqual(ran + again, ["task %02d" % n for n in range(13)])

    def test_a_tick_runs_the_inbox_then_publishes_and_a_bad_tick_does_not_stop_the_thread(self):
        work, out = self.make()
        selfstate.append_inbox(out, "from the page", NOW)
        ran = []
        stops = iter([False, False, True])
        pub = selfstate.Publisher(
            work, str(work / "home"), out, {}, lambda: next(stops), lambda: "2026-12-17", now=lambda: NOW,
            sleep=lambda s: None, queue_add=lambda title, workdir=None: ran.append(title) or "Q-0200")
        pub.run()
        self.assertEqual(ran, ["from the page"])
        data = json.loads(Path(out, selfstate.STATE_FILE).read_text(encoding="utf-8"))
        self.assertEqual(data["state"]["extras"]["inbox"], [{"title": "from the page", "result": "Q-0200"}])
        calls = []

        def broken_collect(*a, **k):
            calls.append(1)
            raise RuntimeError("bad tick")

        stops = iter([False, False, True])
        pub = selfstate.Publisher(work, str(work), out, {}, lambda: next(stops), lambda: "d", sleep=lambda s: None)
        real = selfstate.collect
        selfstate.collect = broken_collect
        try:
            pub.run()
        finally:
            selfstate.collect = real
        self.assertEqual(len(calls), 2)

    def test_start_needs_the_folder_variable(self):
        work, out = self.make()
        self.assertIsNone(selfstate.start(work, str(work), {}, lambda: True, lambda: "d"))
        thread = selfstate.start(work, str(work), {selfstate.ENV_DIR: out}, lambda: True, lambda: "d", sleep=lambda s: None)
        thread.join(5)
        self.assertFalse(thread.is_alive())


class NoLinkTests(unittest.TestCase):
    def test_a_root_that_is_a_link_is_not_connected(self):
        work = plant_root(self)
        holder = Path(tempfile.mkdtemp(prefix="umwayi-selflink-"))
        self.addCleanup(lambda: __import__("shutil").rmtree(holder, ignore_errors=True))
        os.symlink(work, holder / "root")
        ctx, store, admin, user, other = make_self_ctx(self, holder / "root")
        status, _h, _b, data = call(ctx, "GET", "/api/self/state", admin["id"])
        self.assertEqual((status, data["error"]), (404, selfview.NOT_CONNECTED))

    def test_a_state_file_that_is_a_link_is_not_connected(self):
        holder = Path(tempfile.mkdtemp(prefix="umwayi-selflink-"))
        self.addCleanup(lambda: __import__("shutil").rmtree(holder, ignore_errors=True))
        (holder / "real.json").write_text("{}", encoding="utf-8")
        os.symlink(holder / "real.json", holder / selfstate.STATE_FILE)
        ctx, store, admin, user, other = make_self_ctx(self, None, holder / selfstate.STATE_FILE)
        status, _h, _b, data = call(ctx, "GET", "/api/self/state", admin["id"])
        self.assertEqual((status, data["error"]), (404, selfview.NOT_CONNECTED))

    def test_a_goal_file_or_queue_file_that_is_a_link_is_not_followed(self):
        work = plant_root(self)
        outside = Path(tempfile.mkdtemp(prefix="umwayi-selfoutside-"))
        self.addCleanup(lambda: __import__("shutil").rmtree(outside, ignore_errors=True))
        (outside / "goal.md").write_text("OUTSIDE GOAL TEXT\n", encoding="utf-8")
        (outside / "queue.md").write_text(taskqueue.TEMPLATE + "| Q-0500 | task | OUTSIDE ROW | open | r |  |  |\n", encoding="utf-8")
        os.unlink(work / "main-goal.md")
        os.unlink(work / "queue.md")
        os.symlink(outside / "goal.md", work / "main-goal.md")
        os.symlink(outside / "queue.md", work / "queue.md")
        ctx, store, admin, user, other = make_self_ctx(self, work)
        for path in ("/api/self/state", "/api/self/board"):
            status, _h, body, _d = call(ctx, "GET", path, admin["id"])
            self.assertEqual(status, 200, path)
            self.assertNotIn(b"OUTSIDE", body)


class OwnerCommandsTests(unittest.TestCase):
    def test_the_routes_table_names_none_of_the_owner_commands(self):
        for method, path in routes.ROUTES:
            if "/self/" not in path:
                continue
            for word in OWNER_WORDS:
                self.assertNotIn(word, path, (method, path))

    def test_those_paths_are_not_routable_even_for_the_admin(self):
        ctx, store, admin, user, other = make_self_ctx(self, plant_root(self))
        for word in OWNER_WORDS:
            for path in ("/api/self/" + word, "/api/self/goal/" + word, "/api/self/queue/" + word,
                         "/api/self/logbook/" + word, "/api/self/pr/7/" + word):
                for method in ("GET", "POST", "PUT", "DELETE"):
                    status = call(ctx, method, path, admin["id"], body={} if method != "GET" else None)[0]
                    self.assertIn(status, (404, 405), (method, path))
        self.assertEqual(ctx.queued, [])

    def test_no_code_path_runs_an_owner_command(self):
        repo = Path(selfview.__file__).resolve().parent.parent
        self.assertNotIn("subprocess", (repo / "umwayi" / "selfview.py").read_text(encoding="utf-8"))
        published = (repo / "deploy" / "selfstate.py").read_text(encoding="utf-8")
        for quoted in ('"merge"', '"approve"', '"answer"', '"seal"', '"stop"', '"goal"', '"logbook"'):
            self.assertNotIn(quoted, published, quoted)
        page = (repo / "accounts-ui" / "self.html").read_text(encoding="utf-8")
        for word in ("<button", ):
            self.assertEqual(page.count(word), 2)  # the add task button and the send button, nothing else


class BoundaryTests(unittest.TestCase):
    def test_selfview_imports_no_network_no_subprocess_no_deploy_and_no_clock_call(self):
        import ast

        repo = Path(selfview.__file__).resolve().parent.parent
        tree = ast.parse((repo / "umwayi" / "selfview.py").read_text(encoding="utf-8"))
        names = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                names.update(alias.name.split(".")[0] for alias in node.names)
            elif isinstance(node, ast.ImportFrom) and node.module:
                names.add(node.module.split(".")[0])
        for banned in ("urllib", "http", "socket", "ssl", "subprocess", "deploy", "requests", "time", "datetime"):
            self.assertNotIn(banned, names, banned)

    def test_the_driver_hook_starts_nothing_without_the_variable(self):
        from deploy import driver

        class Fake:
            environ = {}
            root = home = Path(".")
            stop_asked = staticmethod(lambda: False)
            today = staticmethod(lambda: "d")

        self.assertIsNone(driver.Driver.start_self_state(Fake()))


if __name__ == "__main__":
    unittest.main()
