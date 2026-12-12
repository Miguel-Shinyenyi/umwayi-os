"""The proof harness (G-0256 T-08): what the owner runs after the build, each run writing one result row.

    python3 -m deploy.proof table [FILE]                          the rows so far, as a table
    python3 -m deploy.proof probe FILE 'JSON'                     record what `modal run ...::probe` printed
    python3 -m deploy.proof snapshot FILE HOME STORE              save HOME, restore it elsewhere, compare every file
    python3 -m deploy.proof conflict FILE SECONDS yes|no          record how long the loop took to clear a conflict
    python3 -m deploy.proof kill-resume FILE ROOT GOAL            kill a goal loop in the middle of a task, start it again,
                                                                  and see the task go on from its kept work
    python3 -m deploy.proof conflict-watch FILE ROOT NUMBER       wait until pull request NUMBER conflicts with main, then
                                                                  time how long until it no longer does

Two projects at once is `two_projects`, called with two drivers (the owner's real ones, or a test's). A row holds a
name, yes or no, the time, and facts that are numbers, yes or no, or fixed words: never output, a path or a secret.
Nothing here is proof by itself: a row says what one run showed. Standard library only.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import sys
import tempfile
import threading
import time
from pathlib import Path

from deploy import snapshot

RESULTS = "proof-results.jsonl"
PROBE_KEYS = ("useradd", "runuser", "flock_disk", "flock_dir_disk", "flock_volume", "flock_dir_volume", "volume_keeps_owner")
_NAME = re.compile(r"[a-z][a-z0-9_]{1,39}")
_WORD = re.compile(r"[A-Za-z0-9_.:-]{0,64}")


def _fact(v):
    if isinstance(v, bool) or v is None:
        return v
    if isinstance(v, (int, float)):
        return round(v, 1)
    return v if isinstance(v, str) and _WORD.fullmatch(v) else "not_shown"


def record(path, name: str, ok: bool, facts=None, now=time.time) -> dict:
    """Append one row (a new file, then a rename). The row that was written."""
    if not _NAME.fullmatch(name):
        raise ValueError("a row needs a short name")
    row = {"name": name, "ok": bool(ok), "when": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(now())),
           "facts": {str(k)[:40]: _fact(v) for k, v in sorted((facts or {}).items())}}
    old = Path(path).read_text(encoding="utf-8") if Path(path).exists() else ""
    tmp = f"{path}.tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(old + json.dumps(row, sort_keys=True) + "\n")
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)
    return row


def rows(path) -> list:
    out = []
    try:
        for line in Path(path).read_text(encoding="utf-8").splitlines():
            try:
                r = json.loads(line)
                if isinstance(r, dict) and {"name", "ok", "when", "facts"} <= set(r):
                    out.append(r)
            except ValueError:
                continue
    except OSError:
        pass
    return out


def table(path) -> list:
    lines = ["| run | result | when | facts |", "| --- | --- | --- | --- |"]
    for r in rows(path):
        facts = ", ".join(f"{k} {v}" for k, v in r["facts"].items()) or "none"
        lines.append(f"| {r['name']} | {'yes' if r['ok'] else 'NO'} | {r['when']} | {facts} |")
    return lines


def probe_row(path, probe: dict) -> dict:
    """The probe's facts. Yes only when users can be made and the disk locks: what the design needs."""
    facts = {k: probe.get(k) for k in PROBE_KEYS}
    ok = all(probe.get(k) is True for k in ("useradd", "runuser", "flock_disk")) and probe.get("flock_dir_disk") is not False
    return record(path, "probe", ok, facts)


def tree_digest(folder) -> str:
    """One hash over every file's path, mode and content, and every link's target."""
    h = hashlib.sha256()
    base = Path(folder)
    for p in sorted(base.rglob("*")):
        rel = str(p.relative_to(base)).encode()
        if p.is_symlink():
            h.update(b"L" + rel + b"\0" + os.readlink(p).encode())
        elif p.is_file():
            h.update(b"F" + rel + b"\0" + oct(p.stat().st_mode & 0o777).encode() + hashlib.sha256(p.read_bytes()).digest())
        else:
            h.update(b"D" + rel)
    return h.hexdigest()


def snapshot_row(path, home, store) -> dict:
    """Save `home`, restore it into a new folder as a new container would, and compare every file."""
    start = time.monotonic()
    n = snapshot.save(home, store)
    back = tempfile.mkdtemp(prefix="umwayi-proof-")
    try:
        got = snapshot.restore(store, os.path.join(back, "home")) if n else None
        same = got == n and n is not None and tree_digest(home) == tree_digest(os.path.join(back, "home"))
    finally:
        shutil.rmtree(back, ignore_errors=True)
    return record(path, "snapshot_restore", same, {"saved": n, "restored": got, "seconds": time.monotonic() - start})


def two_projects(path, drivers) -> dict:
    """Run the slices of two (or more) drivers at the same time. Yes when each ended in order and no two share a home."""
    results, threads = {}, []
    start = time.monotonic()
    for d in drivers:
        t = threading.Thread(target=lambda d=d: results.__setitem__(d.p.id, d.run()), daemon=True)
        threads.append(t)
        t.start()
    for t in threads:
        t.join()
    homes = [str(Path(d.home).resolve()) for d in drivers]
    apart = len(set(homes)) == len(homes) and not any(a != b and (a + os.sep).startswith(b + os.sep) for a in homes for b in homes)
    ok = apart and len(results) == len(drivers) and all(r.exit == 0 for r in results.values())
    facts = {"projects": len(drivers), "homes_apart": apart, "seconds": time.monotonic() - start}
    facts.update({f"exit_{k.replace('-', '_')}": r.exit for k, r in results.items()})
    return record(path, "two_projects", ok, facts)


def conflict_row(path, seconds: float, cleared: bool) -> dict:
    return record(path, "conflict_with_outside_pr", cleared, {"seconds_to_clear": seconds, "cleared": cleared})


KILL_WAIT_S = 1800  # how long kill-resume waits for a task to be running, and then for it to leave the queue again
WATCH_S = 4 * 3600


def _loop_argv(root: str, goal: str) -> list:
    return [sys.executable, "-m", "umwayi", "--root", root, "goal", "loop", goal, "--wait-seconds", "5"]


def _running_task(root, goal):
    from umwayi import goalstate as gs
    try:
        for task in gs.list_tasks(root, goal):
            if gs.read_task(root, goal, task)["state"] == "running":
                return task
    except Exception:  # noqa: BLE001  a record that cannot be read now is read again a second later
        return None
    return None


def kill_resume(path, root, goal, spawn=None, sleep=time.sleep, wait_s=KILL_WAIT_S, state=None) -> dict:
    """Start `goal loop GOAL`, wait until a task is running, kill the loop's whole process group (as a container that
    ends does), start the loop again, and watch that task: yes when it was put back to `queued (resumed)` and then left
    the queue again without a queue row or a person. Real helpers spend real credits: the owner's run."""
    import signal
    import subprocess
    from umwayi import goalstate as gs
    tool = str(Path(__file__).resolve().parent.parent)
    spawn = spawn or (lambda argv: subprocess.Popen(argv, cwd=tool, start_new_session=True, stdin=subprocess.DEVNULL,
                                                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                                    env={**os.environ, "PYTHONPATH": tool}))
    state = state or (lambda task: tuple(gs.read_task(root, goal, task)[k] for k in ("state", "reason")))
    facts, ok, start = {}, False, time.monotonic()
    first = spawn(_loop_argv(str(root), goal))
    second = None
    try:
        task = None
        for _ in range(int(wait_s)):
            task = _running_task(root, goal)
            if task or first.poll() is not None:
                break
            sleep(1)
        if not task:
            return record(path, "kill_resume", False, {"why": "no_task_ran"})
        try:
            os.killpg(first.pid, signal.SIGKILL)
        except (ProcessLookupError, PermissionError):
            first.kill()
        first.wait()
        facts["killed_after_s"] = time.monotonic() - start
        second = spawn(_loop_argv(str(root), goal))
        seen = []
        for _ in range(int(wait_s)):
            now = state(task)
            if not seen or seen[-1] != now:
                seen.append(now)
            if ("queued", "resumed") in seen and now[0] not in ("queued", "running"):
                break
            if second.poll() is not None and now[0] in ("queued", "running"):
                break
            sleep(1)
        facts["resumed"] = ("queued", "resumed") in seen
        facts["ended_as"] = seen[-1][0].replace(" ", "_") if seen else "unknown"
        facts["seconds"] = time.monotonic() - start
        ok = facts["resumed"] and facts["ended_as"] in ("in_review", "merged")
    finally:
        for p in (first, second):
            if p is not None and p.poll() is None:
                try:
                    os.killpg(p.pid, signal.SIGTERM)
                except (ProcessLookupError, PermissionError):
                    p.terminate()
                p.wait()
    return record(path, "kill_resume", ok, facts)


def _mergeable(root: str, number: int):
    import subprocess
    p = subprocess.run(["gh", "pr", "view", str(number), "--json", "mergeable,state", "--jq", ".state + \" \" + .mergeable"],
                       cwd=root, capture_output=True, text=True, timeout=120, check=False)
    return p.stdout.strip() if p.returncode == 0 else None


def conflict_watch(path, root, number: int, ask=_mergeable, sleep=time.sleep, every_s=30, watch_s=WATCH_S) -> dict:
    """Wait until GitHub says pull request NUMBER conflicts with main (an outside pull request merged), then time how
    long until it no longer does (the loop merged main into it) or it is closed. It only reads."""
    began = conflict_at = None
    waited = 0
    while waited <= watch_s:
        answer = ask(str(root), number) or ""
        state, _, mergeable = answer.partition(" ")
        if conflict_at is None and mergeable == "CONFLICTING":
            conflict_at = waited
        elif conflict_at is not None and (mergeable == "MERGEABLE" or state in ("MERGED", "CLOSED")):
            return conflict_row(path, waited - conflict_at, mergeable == "MERGEABLE" or state == "MERGED")
        if began is None:
            began = waited
        sleep(every_s)
        waited += every_s
    return record(path, "conflict_with_outside_pr", False,
                  {"why": "never_conflicted" if conflict_at is None else "not_cleared", "watched_s": waited})


def main(argv=None, out=print) -> int:
    argv = sys.argv[1:] if argv is None else list(argv)
    try:
        if argv[:1] == ["table"] and len(argv) <= 2:
            for line in table(argv[1] if len(argv) == 2 else RESULTS):
                out(line)
            return 0
        if argv[:1] == ["probe"] and len(argv) == 3:
            probe = json.loads(argv[2].replace("'", '"').replace("True", "true").replace("False", "false"))
            row = probe_row(argv[1], probe if isinstance(probe, dict) else {})
        elif argv[:1] == ["snapshot"] and len(argv) == 4 and Path(argv[2]).is_dir():
            row = snapshot_row(argv[1], argv[2], argv[3])
        elif argv[:1] == ["conflict"] and len(argv) == 4 and argv[3] in ("yes", "no"):
            row = conflict_row(argv[1], float(argv[2]), argv[3] == "yes")
        elif argv[:1] == ["kill-resume"] and len(argv) == 4 and Path(argv[2]).is_dir():
            row = kill_resume(argv[1], argv[2], argv[3])
        elif argv[:1] == ["conflict-watch"] and len(argv) == 4 and Path(argv[2]).is_dir() and int(argv[3]) > 0:
            row = conflict_watch(argv[1], argv[2], int(argv[3]))
        else:
            raise ValueError
    except (ValueError, IndexError, OSError):
        out("usage: python3 -m deploy.proof table [FILE] | probe FILE JSON | snapshot FILE HOME STORE | conflict FILE SECONDS "
            "yes|no | kill-resume FILE ROOT GOAL | conflict-watch FILE ROOT NUMBER")
        return 64
    out(f"{row['name']}: {'yes' if row['ok'] else 'NO'}")
    return 0 if row["ok"] else 2


if __name__ == "__main__":
    sys.exit(main())
