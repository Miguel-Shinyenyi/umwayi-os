"""One record per notification in the notify state file (G-M0033 T-01).

Each send attempt through `notify.tell` keeps a record with the UTC time, the
text and the result word (`sent`, `not sent`, `no topic`), never the topic, so
a missed alert can be told from a sent one.
"""
import json
import tempfile
import unittest
from unittest import mock
from datetime import datetime, timezone
from pathlib import Path

from deploy import notify, rootstate as rs

DAY = "2026-12-11"
TOPIC = "Zx9" * 8


def state(**kw):
    base = dict(kill=False, spent_uu=0, owner_rows=(), tasks={}, plans=(), pulls={})
    base.update(kw)
    return rs.RootState(**base)


def read_file(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


class DeliveryRecordTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name) / "state.json"
        self.env = {notify.TOPIC_ENV: TOPIC}
        self.clock = lambda: datetime(2026, 12, 16, 9, 5, 7, tzinfo=timezone.utc)

    def test_a_send_the_server_takes_keeps_time_text_and_sent(self):
        def post(url, data, headers):
            return 200

        ok, bad = notify.tell("toy", DAY, None, state(tasks={("G-0001", "T-01"): "failed"}), 100,
                              self.path, self.env, post, clock=self.clock, log=lambda line: None)
        self.assertEqual((ok, bad), (2, 0))
        data = read_file(self.path)
        self.assertEqual(len(data["records"]), 2)
        for record in data["records"]:
            self.assertEqual(record["result"], "sent")
            self.assertEqual(record["time"], "2026-12-16T09:05:07Z")
            self.assertIsInstance(record["text"], str)
            self.assertNotIn(TOPIC, record["text"])
        texts = [r["text"] for r in data["records"]]
        self.assertTrue(any("failed" in t for t in texts))
        self.assertNotIn(TOPIC, self.path.read_text())

    def test_a_refused_or_raised_send_keeps_not_sent_and_is_not_remembered(self):
        calls = []

        def refused(url, data, headers):
            return 500

        def boom(url, data, headers):
            raise OSError("down")

        for post in (refused, boom):
            path = Path(self.tmp.name) / f"s-{len(calls)}.json"
            calls.append(path)
            ok, bad = notify.tell("toy", DAY, None, state(kill=True), 100, path,
                                  self.env, post, clock=self.clock, log=lambda line: None)
            self.assertEqual(ok, 0)
            self.assertGreater(bad, 0)
            data = read_file(path)
            self.assertTrue(data["records"])
            for record in data["records"]:
                self.assertEqual(record["result"], "not sent")
                self.assertTrue(record["time"])
            loaded = notify.load_sent(path)
            self.assertEqual(loaded["sent"], [])
            # the next look with a working server sends everything again
            ok, bad = notify.tell("toy", DAY, None, state(kill=True), 100, path,
                                  self.env, lambda *a: 200, clock=self.clock, log=lambda line: None)
            self.assertEqual(bad, 0)
            self.assertGreater(ok, 0)

    def test_no_usable_topic_keeps_no_topic_and_never_the_topic(self):
        for env in ({}, {notify.TOPIC_ENV: "short"}, {notify.TOPIC_ENV: TOPIC + "/x"}):
            path = Path(self.tmp.name) / f"n-{len(str(env))}-{len(env)}.json"
            if path.exists():
                path.unlink()
            ok, bad = notify.tell("toy", DAY, None, state(kill=True), 100, path,
                                  env, lambda *a: 200, clock=self.clock, log=lambda line: None)
            self.assertEqual(ok, 0)
            self.assertGreater(bad, 0)
            data = read_file(path)
            for record in data["records"]:
                self.assertEqual(record["result"], "no topic")
                self.assertTrue(record["time"])
                self.assertNotIn(TOPIC, record["text"])
            self.assertNotIn(TOPIC, path.read_text())
        # a text that names the topic is masked before it is kept
        path = Path(self.tmp.name) / "masked.json"
        msg = notify.Message("k", "owner", f"a text with {TOPIC} in it")
        notify.tell("toy", DAY, None, state(), 100, path, self.env,
                    lambda *a: 200, extra=[msg], clock=self.clock, log=lambda line: None)
        data = read_file(path)
        self.assertTrue(data["records"])
        for record in data["records"]:
            self.assertNotIn(TOPIC, record["text"])
        self.assertNotIn(TOPIC, path.read_text())

    def test_records_are_cut_to_the_newest_and_old_files_load(self):
        many = [notify.Message(f"k-{n}", "owner", f"Notice number {n}.") for n in range(notify.MAX_RECORDS + 50)]
        notify.tell("toy", DAY, None, state(), 100, self.path, self.env,
                    lambda *a: 200, extra=many, clock=self.clock, log=lambda line: None)
        data = read_file(self.path)
        self.assertEqual(len(data["records"]), notify.MAX_RECORDS)
        self.assertEqual(data["records"][-1]["text"], notify.digest("toy", DAY, state(), 100).text)
        self.assertEqual(data["records"][-2]["text"], f"Notice number {notify.MAX_RECORDS + 49}.")
        # a state file from before records existed loads as before, with no records
        old = Path(self.tmp.name) / "old.json"
        old.write_text(json.dumps({"sent": ["a"], "digest": DAY}))
        self.assertEqual(notify.load_sent(old), {"sent": ["a"], "digest": DAY, "records": []})


class FailurePathTests(unittest.TestCase):
    """G-0484 (guide review G-0365, point 5): a state file that cannot be written or read never stops the next slice."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name) / "state.json"
        self.env = {notify.TOPIC_ENV: TOPIC}
        self.clock = lambda: datetime(2026, 12, 16, 9, 5, 7, tzinfo=timezone.utc)

    def test_a_full_disk_does_not_stop_the_slice_and_the_old_shape_still_reads(self):
        old = {"sent": ["done:G-0001:T-01"], "digest": "2026-12-10"}  # the shape before records existed
        self.path.write_text(json.dumps(old), encoding="utf-8")
        new = state(tasks={("G-0001", "T-02"): "failed"})
        with mock.patch("deploy.notify.os.open", side_effect=OSError(28, "No space left on device")):
            result = notify.tell("toy", DAY, None, new, 100, self.path, self.env, lambda u, d, h: 200,
                                 clock=self.clock, log=lambda line: None)
        self.assertEqual(result, (2, 0))  # it returned, nothing raised
        self.assertEqual(read_file(self.path), old)  # the old file is whole
        loaded = notify.load_sent(self.path)
        self.assertEqual((loaded["sent"], loaded["digest"], loaded["records"]), (["done:G-0001:T-01"], "2026-12-10", []))

    def test_a_write_error_in_the_writer_itself_is_a_false_not_a_raise(self):
        with mock.patch("deploy.notify.os.replace", side_effect=OSError(5, "I/O error")):
            self.assertFalse(notify.save_sent(self.path, {"sent": ["k"], "digest": "", "records": []}))

    def test_the_next_slice_after_a_failed_save_sends_again_and_saves(self):
        new = state(tasks={("G-0001", "T-02"): "failed"})
        with mock.patch("deploy.notify.os.fdopen", side_effect=OSError(28, "full")):
            first = notify.tell("toy", DAY, None, new, 100, self.path, self.env, lambda u, d, h: 200,
                                clock=self.clock, log=lambda line: None)
        self.assertEqual(first, (2, 0))
        self.assertFalse(self.path.exists() and read_file(self.path).get("sent"))
        second = notify.tell("toy", DAY, None, new, 100, self.path, self.env, lambda u, d, h: 200,
                             clock=self.clock, log=lambda line: None)
        self.assertEqual(second, (2, 0))  # nothing was remembered, so the next slice sends again
        self.assertEqual(len(read_file(self.path)["records"]), 2)

    def test_a_corrupt_state_file_reads_as_empty(self):
        empty = {"sent": [], "digest": "", "records": []}
        for text in ("{not json", "", "[1, 2]", '{"sent": "no"}', '{"sent": [1, 2]}', "\x00\x01"):
            self.path.write_text(text, encoding="utf-8")
            self.assertEqual(notify.load_sent(self.path), empty, text)
        self.path.write_bytes(b"\xff\xfe\x00")
        self.assertEqual(notify.load_sent(self.path), empty)


class MaskTests(unittest.TestCase):
    """G-0484 (guide review G-0365, point 6): the topic is masked in the kept text. Fake topics only."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name) / "state.json"
        self.clock = lambda: datetime(2026, 12, 16, 9, 5, 7, tzinfo=timezone.utc)

    def record_of(self, topic, text):
        env = {notify.TOPIC_ENV: topic}
        extra = [notify.Message("k1", "done", text)]
        notify.tell("toy", DAY, None, state(), 100, self.path, env, lambda u, d, h: 200, extra=extra,
                    clock=self.clock, log=lambda line: None)
        records = read_file(self.path)["records"]
        return next(r["text"] for r in records if r["text"].startswith("***") or "***" in r["text"] or text[:3] in r["text"])

    def test_a_topic_inside_a_longer_word_is_masked(self):
        text = "Done: build" + TOPIC + "ing finished"
        got = self.record_of(TOPIC, text)
        self.assertNotIn(TOPIC, got)
        self.assertEqual(got, "Done: build***ing finished")

    def test_a_long_topic_is_masked_in_the_log_line_too(self):
        lines = []
        notify.send(notify.Message("k", "done", "Done: x" + TOPIC + "y"), {notify.TOPIC_ENV: TOPIC}, lambda u, d, h: 200,
                    lines.append, self.clock)
        self.assertEqual(len(lines), 1)
        self.assertNotIn(TOPIC, lines[0])

    def test_a_one_or_two_character_topic_masks_only_whole_tokens(self):
        for topic in ("a", "ab", "xyz"):
            text = f"Done: a cab {topic} and {topic}. also {topic}b"
            masked = notify._mask(text, topic)
            self.assertIn("cab", masked)
            self.assertIn("and", masked)
            self.assertIn(f"{topic}b", masked)  # inside a longer word: left, it is not the topic
            self.assertEqual(masked.count("***"), 2 if topic != "a" else 3, (topic, masked))

    def test_a_short_topic_in_the_state_file_does_not_blank_letters(self):
        text = "Done: a task of the plan"
        got = self.record_of("a", text)
        self.assertEqual(got, "Done: *** task of the plan")  # the lone token a, nothing else

    def test_the_empty_topic_masks_nothing(self):
        self.assertEqual(notify._mask("Done: x", ""), "Done: x")


if __name__ == "__main__":
    unittest.main()
