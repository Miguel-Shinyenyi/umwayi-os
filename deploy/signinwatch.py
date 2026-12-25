"""G-0647 (owner, 2026-12-25): the sign in flow. A helper that is signed out is not drawn (`roleseats` mark `sign_in`). This module
makes the rest of the flow: tell the owner once, wait without blocking, pick the sign in up by itself, and read a one word answer.

  1. Trigger: a helper with a live `sign_in` mark is told to the owner ONCE per helper per cooldown (`COOLDOWN_S`), through `notify`,
     with the one line command that exists (`python3 -m deploy.signin_assist --only NAME` in the Modal login shell, or on the Mac).
     The sign in itself is the CLI's own login, run by the owner with their own keyboard (never captured here).
  2. Wait: nothing blocks. The goal loop goes on with the helpers that are signed in. This step is cheap and runs at the slice start and
     after each loop pass.
  3. Pick up: every `POLL_S` seconds (at most `MAX_PROBES` helpers a step) the real probe of `deploy/signin_assist.py` runs again. When it
     passes, the mark ends and the helper is drawn again at once, with no restart.
  4. Answer: a reply on the topic named by `UMWAYI_NOTIFY_REPLY_TOPIC` (the VALUE is never printed). ntfy polling: `GET SERVER/TOPIC/json?
     poll=1&since=ID` (docs.ntfy.sh/subscribe/api). A reply is one word of data about the sign in: `done` (probe now) or `skip` (stop
     asking and probing for `SKIP_S`), optionally followed by one helper name. Anything else is ignored. A reply never runs a command.

Names, fixed words and counts only. The network is used only in `deploy/notify.py` (`poll_get`, `_post`); `fetch` and `post` here are the seams a test replaces."""
from __future__ import annotations

import json
import os
import re
from pathlib import Path

from deploy import notify

REPLY_TOPIC_ENV = "UMWAYI_NOTIFY_REPLY_TOPIC"  # the topic that the owner answers on (may equal NTFY_TOPIC); the value is a secret
COOLDOWN_S = 6 * 3600  # one notice per helper in this time
POLL_S = 600  # the probe of a signed out helper runs again after this time, unless the owner answered done
SKIP_S = 2 * 3600  # `skip` pauses the notice and the probe of a helper for this time
MAX_PROBES = 3  # helpers probed in one step
MAX_REPLIES = 50
STATE_FILE = "signin-watch.json"
_WORD = re.compile(r"(?i)(done|skip)(?:[ \t]+([a-z0-9-]{2,24}))?")  # one line: spaces and tabs only, no newline between the words
_CLI = re.compile(r"[a-z0-9-]{2,24}")
LINE_TOLD = "Sign in watch: told the owner once about %s (next notice after %d hours)."
LINE_BACK = "Sign in watch: %s is signed in again, its agents are drawn again."
LINE_STILL = "Sign in watch: %s still not signed in (checked by the probe)."
LINE_STILL_SINCE = "Sign in watch: %s still not signed in, for %s (checked by the probe)."  # G-0671 (Q-1327): with the time since the first check
LINE_REPLY = "Sign in watch: reply %s read for %s."
TEXT = ("Sign in needed for %s. In the Modal login shell, or on the Mac, run python3 -m deploy.signin_assist --only %s. "
        "Reply done when finished, or skip to stop asking about %s for 2 hours. Nothing pauses: umwayi keeps working "
        "with the other agents and checks by itself too.")


def _span(seconds) -> str:
    """G-0671: `5 min`, `3 h 10 min` or `2 d 4 h`; whole units, no clock and no date."""
    m = max(0, int(seconds)) // 60
    if m < 60:
        return "%d min" % m
    if m < 2880:
        return "%d h %d min" % (m // 60, m % 60)
    return "%d d %d h" % (m // 1440, m % 1440 // 60)


def parse_reply(text, clis) -> tuple | None:
    """(word, cli or None) for a reply of one word `done` or `skip`, optionally with the name of one helper in `clis`; None otherwise."""
    m = _WORD.fullmatch(text.strip()) if isinstance(text, str) and len(text) <= 60 else None
    if not m:
        return None
    word, cli = m.group(1).lower(), (m.group(2) or "").lower() or None
    if cli is not None and cli not in clis:
        return None
    return word, cli


def read_replies(environ, since, fetch=notify.poll_get) -> tuple:
    """([texts], newest id). One poll of the reply topic; nothing when the name is not set or the server is not usable. Never raises, never
    prints the topic or the URL."""
    topic, server = environ.get(REPLY_TOPIC_ENV, ""), environ.get(notify.SERVER_ENV, notify.DEFAULT_SERVER)
    if not notify._TOPIC.fullmatch(topic) or not (notify._SERVER.fullmatch(server) or notify._TEST_SERVER.fullmatch(server)):
        return [], since
    mark = since if isinstance(since, str) and re.fullmatch(r"[A-Za-z0-9_-]{1,40}", since) else "10m"
    try:
        body = fetch(f"{server}/{topic}/json?poll=1&since={mark}")
    except Exception:  # noqa: BLE001  the error could name the topic
        return [], since
    texts, newest = [], since
    for raw in str(body).splitlines()[:200]:
        try:
            ev = json.loads(raw)
        except ValueError:
            continue
        if isinstance(ev, dict) and ev.get("event") == "message":
            if isinstance(ev.get("id"), str) and re.fullmatch(r"[A-Za-z0-9_-]{1,40}", ev["id"]):
                newest = ev["id"]
            if isinstance(ev.get("message"), str):
                texts.append(ev["message"])
    return texts[:MAX_REPLIES], newest


def load(path) -> dict:
    try:
        data = json.loads(Path(path).read_text())
        if isinstance(data, dict) and isinstance(data.get("clis"), dict):
            return data
    except (OSError, ValueError):
        pass
    return {"since": None, "clis": {}}


def save(path, state) -> bool:
    try:
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        Path(path).write_text(json.dumps(state, sort_keys=True))
        return True
    except OSError:
        return False


def agents_by_cli(root) -> dict:
    """{cli: [agent names]} from the project's agents.yaml; empty when it cannot be read."""
    try:
        from umwayi import agents, clienable
        out = {}
        for a in agents.load(Path(root)):
            out.setdefault(clienable.cli_of(a.platform, getattr(a, "provider", None)), []).append(a.name)
        return out
    except Exception:  # noqa: BLE001
        return {}


def signed_out(root, by_cli, now=None, home=None) -> list:
    """The helpers (CLI words) of which one agent has a live `sign_in` mark."""
    from umwayi import roleseats
    live = roleseats.not_ready(root, now=now, home=home)
    return sorted(c for c, names in by_cli.items() if any(live.get(n) == "sign_in" for n in names))


def out_of_usage(root, by_cli, now=None, home=None) -> list:
    """G-0681e (e2e33 A5): the helpers (CLI words) of which every agent has a live `usage_limit` or `payment_required` mark, so the count of helpers
    in use can leave them out before it says how many work. A helper with one agent left that is not marked is not listed."""
    from umwayi import roleseats
    live = roleseats.not_ready(root, now=now, home=home)
    return sorted(c for c, names in by_cli.items() if names and all(live.get(n) in ("usage_limit", "payment_required") for n in names))


GAP_AFTER_S = 24 * 3600  # G-0681e (RA-4, RA-13): a helper that stays unusable this long gets one gap row
GAP_FILE = "gap-watch.json"
GAP_RECOMMEND = "Plan this gap as a task. Answering this queue item starts nothing."
LINE_GAP = "Gap watch: %s has been unusable for %s, so one gap row was queued (%s)."


def gap_watch(root, conds, now, when, out, add=None, path=None) -> list:
    """G-0681e (RA-4, RA-13): `conds` is `{key: row title}` of the helper conditions that are bad NOW. The first time a key is seen its time is kept in
    `.umwayi/gap-watch.json`; a key seen again after GAP_AFTER_S seconds gets ONE gap row (`taskqueue.add_row`, never when the gap rows are full or an
    open row has the same title) and is not filed twice. A key that is no longer bad is forgotten, so a cure resets the clock (a controller's
    observed-since timestamp, as a Kubernetes node condition has). No model call and no probe. Returns the row ids added. Never raises."""
    added = []
    try:
        from umwayi import gapfeed, taskqueue
        state_path = Path(path) if path else Path(root) / ".umwayi" / GAP_FILE
        state = load(state_path)
        rows = state["clis"]  # the same file shape as the sign in watch: `{"since": None, "clis": {key: {...}}}`
        for key in [k for k in rows if k not in conds]:
            del rows[key]
        for key, title in conds.items():
            row = rows.setdefault(key, {"first": int(now)})
            if row.get("filed") or now - row["first"] < GAP_AFTER_S:
                continue
            if gapfeed.is_full(root) or taskqueue.find_open(root, "task", title) is not None:
                continue
            made, new = (add or taskqueue.add_row)(root, "task", title, GAP_RECOMMEND, when, True)
            row["filed"] = True
            if new:
                added.append(made.id)
                out(LINE_GAP % (key, _span(now - row["first"]), made.id))
        save(state_path, state)
    except Exception as err:  # noqa: BLE001
        out(f"Gap watch: stopped by a fault ({type(err).__name__}), the slice goes on.")
    return added


def step(root, state_path, environ, now, probe, out, post=None, fetch=None, home=None, just_checked=()) -> dict:
    """One cheap pass. `probe(cli)` is True, False or None (the real probe). Returns {"back": [...], "told": [...], "waiting": [...]}.
    Never raises."""
    result = {"back": [], "told": [], "waiting": []}
    try:
        return _step(root, state_path, environ, now, probe, out, post, fetch, home, set(just_checked), result)
    except Exception as err:  # noqa: BLE001
        out(f"Sign in watch: stopped by a fault ({type(err).__name__}), the slice goes on.")
        return result


def _step(root, state_path, environ, now, probe, out, post, fetch, home, just_checked, result) -> dict:
    from umwayi import roleseats
    by_cli = agents_by_cli(root)
    out_clis = signed_out(root, by_cli, now=now, home=home)
    state = load(state_path)
    rows = state["clis"]
    for cli in [c for c in rows if c not in out_clis]:
        del rows[cli]  # signed in again by another way (a login file changed): the notice is forgotten
    if not out_clis:
        save(state_path, state)
        return result
    force = set()
    texts, newest = read_replies(environ, state.get("since"), **({} if fetch is None else {"fetch": fetch}))
    state["since"] = newest
    for text in texts:
        got = parse_reply(text, out_clis)
        if got is None:
            continue
        word, only = got
        for cli in ([only] if only else out_clis):
            if word == "done":
                force.add(cli)
            else:
                rows.setdefault(cli, {})["skip_until"] = int(now) + SKIP_S
            out(LINE_REPLY % (word, cli))
    probed = 0
    for cli in out_clis:
        row = rows.setdefault(cli, {})
        row.setdefault("first", int(now))  # G-0671 (Q-1327): when the watch first saw this helper signed out
        if row.get("skip_until", 0) > now:
            continue
        due = cli in force or (cli not in just_checked and now - row.get("polled", 0) >= POLL_S)
        if not due or probed >= MAX_PROBES:
            continue
        probed += 1
        row["polled"] = int(now)
        try:
            seen = probe(cli)
        except Exception:  # noqa: BLE001
            seen = None
        if seen is True:
            for name in by_cli.get(cli, ()):
                roleseats.mark_ready(root, name)
            out(LINE_BACK % cli)
            result["back"].append(cli)
            del rows[cli]
        else:
            out(LINE_STILL_SINCE % (cli, _span(now - row["first"])) if now - row["first"] >= 60 else LINE_STILL % cli)
    waiting = [c for c in out_clis if c in rows]
    ask = [c for c in waiting if rows[c].get("skip_until", 0) <= now and now - rows[c].get("asked", -COOLDOWN_S) >= COOLDOWN_S]
    for cli in ask:  # one notice for each helper, so the command names it
        text = TEXT % (cli, cli, cli)
        sent = notify.send(notify.Message(f"signin:{cli}:{int(now) // COOLDOWN_S}", "owner", text), environ,
                           **({} if post is None else {"post": post}))
        rows[cli]["asked"] = int(now)  # remembered even when no topic is set, so the log is not filled
        if not sent:
            out("Sign in watch: " + text)  # no topic: the same words are printed here once per cooldown
        out(LINE_TOLD % (cli, COOLDOWN_S // 3600))
        result["told"].append(cli)
    result["waiting"] = waiting
    save(state_path, state)
    return result
