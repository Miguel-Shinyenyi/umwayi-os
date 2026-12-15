"""Documentation layout (tasks.md D.1): the short README, PROJECT.md and one doc per component under docs/.

Checks, on the repo and on temporary copies with a planted fault each:
- every relative link in README.md, PROJECT.md and every docs/*.md resolves to a file in the repo, and an #anchor to a
  heading of that file (headings are read outside code blocks only, with GitHub's way of making an anchor);
- README.md is at most 120 lines;
- no em dash in README.md, PROJECT.md or any file under docs/;
- every component doc has the four parts in order (Purpose, Current state, Decisions log, Open questions) and is under
  600 lines;
- every doc under docs/ can be reached by links from README.md or PROJECT.md (nothing that cannot be traced).
Standard library only; no network: links to http and https pages are not fetched.
"""

import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from tools import generated_files
from umwayi import goaldocs
from umwayi import goalloop, goalrun, goalstate

REPO = Path(__file__).resolve().parents[1]
README_MAX_LINES = 120
DOC_MAX_LINES = 600  # a doc must have fewer lines than this
EM_DASH = "\u2014"
PARTS = ("Purpose", "Current state", "Decisions log", "Open questions")
# docs/ files that are not component docs: they keep their own shape
NOT_COMPONENT = {"KNOWN-LIMITS.md", "DOCS_MAINTENANCE.md", "SECURITY-SCAN.md"}
REQUIRED = ("memory.md", "rules.md", "queue.md", "archive.md", "logbook.md", "automation.md", "helpers.md",
            "workflows.md", "adapters.md", "agent-front-door.md", "scheduled-runs.md", "budget-governor.md",
            "exit-codes.md", "architecture.md", "testing.md", "security.md", "status-log.md", "schedule.md",
            "interface.md", "DOCS_MAINTENANCE.md", "KNOWN-LIMITS.md")

_FENCE = re.compile(r"^\s{0,3}(```|~~~)")
_HEADING = re.compile(r"^(#{1,6})\s+(.*?)\s*#*\s*$")
_LINK = re.compile(r"(?<!!)\[[^\]]*\]\(([^)\s]+)(?:\s+\"[^\"]*\")?\)")
_CODE_SPAN = re.compile(r"`+[^`]*`+")


TESTING_MD_MAX_LINES = 290  # G3: a margin under the doc line cap, so no pull request meets the cap at the last line
GOALS_MD_MAX_LINES = 580  # Q-0423: docs/goals.md met the cap on 2026-12-13 and stopped two tasks; move a section out before this


def margin_problem(name: str, text: str, margin: int = TESTING_MD_MAX_LINES):
    """None, or the sentence of the failure when `text` has more than `margin` lines."""
    n = len(text.split("\n"))
    return None if n <= margin else f"{name} has {n} lines, more than the margin of {margin}: move a section out, do not join lines"


def outside_code(text: str) -> list:
    """(line number, line) of every line outside fenced code blocks."""
    out, fence = [], None
    for n, line in enumerate(text.split("\n"), 1):
        m = _FENCE.match(line)
        if m:
            if fence is None:
                fence = m.group(1)
            elif m.group(1) == fence:
                fence = None
            continue
        if fence is None:
            out.append((n, line))
    return out


def slug(heading: str) -> str:
    """GitHub's anchor for a heading: lowercase, markup and punctuation dropped, spaces to hyphens."""
    text = re.sub(r"`([^`]*)`", r"\1", heading)
    text = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", text)
    text = text.strip().lower()
    text = "".join(ch for ch in text if ch.isalnum() or ch in " -_")
    return text.replace(" ", "-")


def anchors(text: str) -> set:
    seen: dict = {}
    out = set()
    for _n, line in outside_code(text):
        m = _HEADING.match(line)
        if not m:
            continue
        base = slug(m.group(2))
        k = seen.get(base, 0)
        out.add(base if k == 0 else f"{base}-{k}")
        seen[base] = k + 1
    return out


def headings(text: str) -> list:
    return [(len(m.group(1)), m.group(2)) for _n, line in outside_code(text) for m in [_HEADING.match(line)] if m]


def links(text: str) -> list:
    """(line number, target) of every Markdown link outside code blocks and code spans."""
    out = []
    for n, line in outside_code(text):
        for m in _LINK.finditer(_CODE_SPAN.sub("", line)):
            out.append((n, m.group(1)))
    return out


def doc_files(root: Path) -> list:
    files = [root / "README.md", root / "PROJECT.md"]
    files += sorted(p for p in (root / "docs").rglob("*.md"))
    return [p for p in files if p.exists()]


def check(root: Path) -> list:
    """Every problem of the documentation under root, as text. Empty when all is well."""
    root = Path(root).resolve()
    problems = []
    for name in ("README.md", "PROJECT.md"):
        if not (root / name).is_file():
            problems.append(f"{name} is missing")
    for name in REQUIRED:
        if not (root / "docs" / name).is_file():
            problems.append(f"docs/{name} is missing")
    texts = {p.resolve(): p.read_text(encoding="utf-8") for p in doc_files(root)}
    readme = root / "README.md"
    if readme in texts:
        count = len(texts[readme].rstrip("\n").split("\n"))
        if count > README_MAX_LINES:
            problems.append(f"README.md has {count} lines, more than {README_MAX_LINES}")
    for p, text in texts.items():
        rel = p.relative_to(root).as_posix()
        for n, line in enumerate(text.split("\n"), 1):
            if EM_DASH in line:
                problems.append(f"{rel} line {n}: an em dash")
        for n, target in links(text):
            if re.match(r"^[a-z][a-z0-9+.-]*:", target):  # http, https, mailto: not fetched
                continue
            path, _, anchor = target.partition("#")
            dest = (p.parent / path).resolve() if path else p
            try:
                dest.relative_to(root)
            except ValueError:
                problems.append(f"{rel} line {n}: the link {target} points outside the repo")
                continue
            if not dest.exists():
                problems.append(f"{rel} line {n}: the link {target} does not resolve")
                continue
            if anchor and dest.suffix == ".md" and dest.is_file():
                if anchor not in anchors(dest.read_text(encoding="utf-8")):
                    problems.append(f"{rel} line {n}: the anchor #{anchor} is not a heading of {path or rel}")
        if p.parent == root / "docs" and p.name not in NOT_COMPONENT:
            lines = len(text.rstrip("\n").split("\n"))
            if lines >= DOC_MAX_LINES:
                problems.append(f"{rel} has {lines} lines, not under {DOC_MAX_LINES}")
            found = [h for level, h in headings(text) if level == 2 and h in PARTS]
            if found != list(PARTS):
                problems.append(f"{rel}: the parts are {found}, not {list(PARTS)} in this order")
    # nothing under docs/ that cannot be traced from the README or PROJECT.md
    reached, todo = set(), [readme, root / "PROJECT.md"]
    while todo:
        p = todo.pop()
        if p in reached or p not in texts:
            continue
        reached.add(p)
        for _n, target in links(texts[p]):
            path = target.partition("#")[0]
            if path and not re.match(r"^[a-z][a-z0-9+.-]*:", path):
                todo.append((p.parent / path).resolve())
    for p in texts:
        if p.parent == root / "docs" and p not in reached:
            problems.append(f"{p.relative_to(root).as_posix()} cannot be reached by links from README.md or PROJECT.md")
    return problems


class RepoDocsTests(unittest.TestCase):
    def test_the_documentation_has_no_problem(self):
        self.assertEqual(check(REPO), [])

    def test_the_generated_docs_are_what_the_parts_build(self):
        result = goaldocs.check(REPO)
        self.assertEqual(result.code, 0, generated_files.stale_message("docs/status-log.md", result.lines))

    def test_the_snapshot_command_is_in_the_interface_and_exit_code_docs(self):
        interface = (REPO / "docs" / "interface.md").read_text(encoding="utf-8")
        codes = (REPO / "docs" / "exit-codes.md").read_text(encoding="utf-8")
        self.assertIn("`umwayi view snapshot [--out PATH] [--date D]`", interface)
        self.assertNotIn("Specified, not built", interface)
        self.assertRegex(codes, r"`umwayi view snapshot` \| 0 done, 1 .*, 2 .*, 64 .*never 3")

    def test_the_snapshot_file_is_ignored_by_git(self):
        lines = (REPO / ".gitignore").read_text(encoding="utf-8").split("\n")
        self.assertIn(".umwayi/snapshot.json", lines)

    def test_the_readme_example_entry_is_not_a_heading(self):
        for p in doc_files(REPO):
            for _level, h in headings(p.read_text(encoding="utf-8")):
                self.assertNotRegex(h, r"^\d{4}-\d{2}-\d{2}$", f"{p.name}: an example entry read as a heading")


class TestingMdMarginTests(unittest.TestCase):
    def test_docs_testing_md_keeps_a_margin_under_the_cap(self):
        self.assertIsNone(margin_problem("docs/testing.md", (REPO / "docs" / "testing.md").read_text(encoding="utf-8")))

    def test_docs_goals_md_keeps_a_margin_under_the_cap(self):
        """Q-0423: the page was at 599 of fewer than 600 lines, so a task that added one line failed or conflicted."""
        self.assertLess(GOALS_MD_MAX_LINES, DOC_MAX_LINES)
        self.assertIsNone(margin_problem("docs/goals.md", (REPO / "docs" / "goals.md").read_text(encoding="utf-8"),
                                         GOALS_MD_MAX_LINES))

    def test_planted_fault_a_page_over_the_margin_fails(self):
        self.assertIsNone(margin_problem("x.md", "\n".join(["line"] * TESTING_MD_MAX_LINES)))
        self.assertIn("more than the margin of 290", margin_problem("x.md", "\n".join(["line"] * (TESTING_MD_MAX_LINES + 1))))


class MacOnlyFailuresDocsTests(unittest.TestCase):
    """G-0179-T-04: docs/goals.md names the tests that fail on a Mac only, one list item each."""

    def items(self):
        text = (REPO / "docs" / "goals.md").read_text(encoding="utf-8")
        self.assertIn("\n### Mac only failures\n", text)
        section = text.split("\n### Mac only failures\n", 1)[1].split("\n##", 1)[0]
        return [ln for ln in section.splitlines() if ln.startswith("- ")]

    def test_both_proc_tests_of_the_serve_wire_module_are_named_as_mac_only_failures(self):
        for name in ("BindTests.test_the_socket_listens_on_127_0_0_1_only_and_no_flag_variable_or_setting_changes_it",
                     "GateOnTheWireTests.test_a_seeded_fuzz_never_gives_a_2xx_leaves_the_server_alive_and_prints_no_traceback"):
            with self.subTest(name=name):
                self.assertIn(f"def {name.split('.')[1]}(", (REPO / "tests/serve/test_wire.py").read_text(encoding="utf-8"))
                self.assertTrue([ln for ln in self.items() if "Mac only failure" in ln
                                 and "`tests/serve/test_wire.py`" in ln and f"`{name}`" in ln])

    def test_the_agents_chat_tests_are_named_as_mac_only_failures(self):
        self.assertTrue((REPO / "tests/agents/test_agents_chat.py").is_file())
        self.assertTrue([ln for ln in self.items()
                         if "Mac only failure" in ln and "`tests/agents/test_agents_chat.py`" in ln])

    def test_every_test_the_section_names_is_a_test_of_the_file_it_names(self):
        """The panel refused the first text (pull request 403): it named failures no one had run. A name that is not
        a test of its file would be the same fault again, so each `Class.test_name` of an item is looked up."""
        import ast
        import re
        seen = 0
        for item in self.items():
            path = re.search(r"`(tests/[a-z_/]+\.py)`", item).group(1)
            tree = ast.parse((REPO / path).read_text(encoding="utf-8"))
            have = {f"{c.name}.{f.name}" for c in tree.body if isinstance(c, ast.ClassDef)
                    for f in c.body if isinstance(f, ast.FunctionDef)}
            for name in re.findall(r"`([A-Z][A-Za-z0-9]*\.test_[a-z0-9_]+)`", item):
                seen += 1
                self.assertIn(name, have, f"{path} has no test {name}")
        self.assertEqual(seen, 8, "two tests of the wire file and six of the chat file were measured on 2026-12-14")


class RepairLockGuideTests(unittest.TestCase):
    """G-0214-T-01: the review queue guide says how a stale repair lock is cleared. The facts it states are read from the
    code, and its operator steps are run against a process that holds the real lock in a temporary root. The holder
    only sleeps: it stands for a hung repair, it is not one."""

    HOLD = ("import subprocess, sys, time\n"
            "from umwayi import goalrun\n"
            "with goalrun.repair_lock(sys.argv[1]):\n"
            "    child = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(30)'], start_new_session=True,\n"
            "                             stdout=subprocess.DEVNULL)\n"
            "    print(child.pid, flush=True)\n"
            "    time.sleep(60)\n")

    def section(self):
        text = (REPO / "docs" / "review-queue-design.md").read_text(encoding="utf-8")
        head = "\n## Clearing a stale repair lock\n"
        self.assertIn(head, text)
        return text.split(head, 1)[1].split("\n## ", 1)[0]

    def holder(self):
        tmp = tempfile.TemporaryDirectory(prefix="umwayi-lock-")
        self.addCleanup(tmp.cleanup)
        env = {**os.environ, "PYTHONPATH": str(REPO)}
        proc = subprocess.Popen([sys.executable, "-B", "-c", self.HOLD, tmp.name], env=env, stdout=subprocess.PIPE,
                                text=True)
        self.addCleanup(proc.stdout.close)
        self.addCleanup(proc.wait)
        self.addCleanup(proc.kill)
        child = int(proc.stdout.readline())
        self.addCleanup(os.kill, child, signal.SIGKILL)
        return tmp.name, proc, child

    def assert_held(self, root):
        with self.assertRaises(goalstate.GoalLockBusy) as caught:
            with goalrun.repair_lock(root):
                pass
        return str(caught.exception)

    def listed(self, root):
        """The process ids that step 1 of the guide shows, by the command the guide gives."""
        command = re.search(r"run `(lsof [^`]+)`", self.section()).group(1).split()
        command[0] = shutil.which("lsof") or "/usr/sbin/lsof"
        out = subprocess.run(command, cwd=root, capture_output=True, text=True, timeout=30).stdout
        return [int(line.split()[1]) for line in out.splitlines()[1:]]

    def test_the_guide_names_the_lock_the_timeout_and_the_messages_as_the_code_has_them(self):
        section = self.section()
        self.assertIn("**Lock timeout: none.**", section)
        self.assertIn(f"`{goalrun.REPAIR_LOCK_REL}`", section)
        self.assertIn(f"{goalloop.REPAIR_S} seconds (`REPAIR_S` in `umwayi/goalloop.py`)", section)
        root, _proc, _child = self.holder()
        message = "another umwayi goal repair holds the repair lock"
        self.assertIn(f"`{message}`", section)
        self.assertIn(message, self.assert_held(root))
        loop = (REPO / "umwayi" / "goalloop.py").read_text(encoding="utf-8")
        for start in ("Main merge waits", "Publish merge waits"):
            self.assertIn(f"`{start}`", section)
            self.assertIn(f"{start}: a goal run or another goal command holds a goal lock.", loop)

    def test_the_steps_of_the_guide_find_the_holder_and_clear_the_lock(self):
        section = self.section()
        root, proc, _child = self.holder()
        self.assertEqual(self.listed(root), [proc.pid])
        self.assert_held(root)
        self.assertIn("`kill <pid>`", section)
        proc.terminate()  # what `kill <pid>` sends
        proc.wait(timeout=30)
        self.assertEqual(self.listed(root), [])
        with goalrun.repair_lock(root):
            pass
        self.assertTrue((Path(root) / goalrun.REPAIR_LOCK_REL).is_file())

    def test_a_process_the_holder_started_outlives_a_forced_kill_and_holds_no_lock(self):
        section = self.section()
        self.assertIn("`kill -9 <pid>`", section)
        self.assertIn("can outlive a killed parent", section)
        root, proc, child = self.holder()
        proc.kill()
        proc.wait(timeout=30)
        os.kill(child, 0)  # still running
        self.assertEqual(self.listed(root), [])
        with goalrun.repair_lock(root):
            pass

    def test_deleting_the_lock_file_lets_a_second_repair_run_at_once(self):
        self.assertIn("**Never delete the lock file.**", self.section())
        root, proc, _child = self.holder()
        (Path(root) / goalrun.REPAIR_LOCK_REL).unlink()
        with goalrun.repair_lock(root):
            self.assertIsNone(proc.poll())  # the first holder still runs, and so two hold "the" lock


class PlantedFaultTests(unittest.TestCase):
    """The checker itself: each planted fault, in a temporary copy, is found. The repo is never changed."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(prefix="umwayi-docs-")
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name) / "repo"
        self.root.mkdir()
        for name in ("README.md", "PROJECT.md"):
            if (REPO / name).exists():
                shutil.copy2(REPO / name, self.root / name)
        if (REPO / "docs").is_dir():
            shutil.copytree(REPO / "docs", self.root / "docs")
        # the targets of links outside the docs, so only the planted fault can fail
        for p in doc_files(REPO):
            for _n, target in links(p.read_text(encoding="utf-8")):
                path = target.partition("#")[0]
                if not path or re.match(r"^[a-z][a-z0-9+.-]*:", path):
                    continue
                src = (p.parent / path).resolve()
                try:
                    rel = src.relative_to(REPO)
                except ValueError:
                    continue
                dest = self.root / rel
                if src.is_file() and not dest.exists():
                    dest.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(src, dest)
                elif src.is_dir():
                    dest.mkdir(parents=True, exist_ok=True)

    def plant(self, rel: str, text: str, append: bool = True):
        p = self.root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        old = p.read_text(encoding="utf-8") if p.exists() and append else ""
        p.write_text(old + text, encoding="utf-8")

    def assert_found(self, fragment: str):
        problems = check(self.root)
        self.assertTrue(any(fragment in x for x in problems), f"{fragment!r} not in {problems}")

    def test_the_copy_is_clean_before_any_plant(self):
        self.assertEqual(check(self.root), [])

    def test_a_broken_link(self):
        self.plant("docs/memory.md", "\nSee [nothing](no-such-file.md).\n")
        self.assert_found("the link no-such-file.md does not resolve")

    def test_an_anchor_that_does_not_exist(self):
        self.plant("docs/memory.md", "\nSee [nothing](rules.md#no-such-heading).\n")
        self.assert_found("the anchor #no-such-heading is not a heading of rules.md")

    def test_a_link_inside_a_code_block_is_not_checked(self):
        self.plant("docs/memory.md", "\n```\n[x](no-such-file.md)\n```\n")
        self.assertEqual(check(self.root), [])

    def test_a_readme_of_121_lines(self):
        text = (self.root / "README.md").read_text(encoding="utf-8").rstrip("\n").split("\n")
        self.plant("README.md", "\n".join(text + ["x"] * (README_MAX_LINES + 1 - len(text))) + "\n", append=False)
        self.assert_found(f"README.md has {README_MAX_LINES + 1} lines")

    def test_an_em_dash(self):
        for rel in ("README.md", "PROJECT.md", "docs/rules.md", "docs/KNOWN-LIMITS.md"):
            with self.subTest(rel=rel):
                self.plant(rel, "\nA line with an em dash " + EM_DASH + " here.\n")
                self.assert_found(f"{rel} line ")

    def test_a_doc_of_600_lines(self):
        text = (self.root / "docs" / "queue.md").read_text(encoding="utf-8").rstrip("\n").split("\n")
        self.plant("docs/queue.md", "\n".join(text + ["x"] * (DOC_MAX_LINES - len(text))) + "\n", append=False)
        self.assert_found(f"docs/queue.md has {DOC_MAX_LINES} lines")

    def test_a_doc_missing_one_of_the_four_parts(self):
        for part in PARTS:
            with self.subTest(part=part):
                p = self.root / "docs" / "archive.md"
                original = p.read_text(encoding="utf-8")
                p.write_text(original.replace(f"\n## {part}\n", "\n## Something else\n"), encoding="utf-8")
                self.assert_found("docs/archive.md: the parts are")
                p.write_text(original, encoding="utf-8")

    def test_a_doc_nothing_links_to(self):
        self.plant("docs/orphan.md", "# Orphan\n\n## Purpose\n\nx\n\n## Current state\n\nx\n\n## Decisions log\n\n"
                                     "x\n\n## Open questions\n\nx\n", append=False)
        self.assert_found("docs/orphan.md cannot be reached")

    def test_a_missing_required_doc(self):
        (self.root / "docs" / "schedule.md").unlink()
        self.assert_found("docs/schedule.md is missing")


class SlugTests(unittest.TestCase):
    def test_github_anchors(self):
        self.assertEqual(slug("Layer 9: adapters"), "layer-9-adapters")
        self.assertEqual(slug("The `budget_check` rule"), "the-budget_check-rule")
        self.assertEqual(slug("Decisions log"), "decisions-log")
        self.assertEqual(anchors("# A\n## A\n```\n## B\n```\n"), {"a", "a-1"})


if __name__ == "__main__":
    unittest.main()
