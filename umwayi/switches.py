"""G-0375 (guide G-0345 point 1, G-0346 point 4): one switch for each step of a slice that spends the owner's subscription
requests, which the budget governor does not count. Pure rules and fixed lines; it starts no program and reads no network.

A switch is OFF unless the owner turned it on. Three ways, in this order: the word `0` in the step's environment variable is
always off; the word `1` is on (local runs); otherwise the flag file `SWITCH_<NAME>` next to the snapshots is on (the owner
writes it with `python3 -m deploy.container switch PROJECT NAME on`). A switch that is off changes nothing else: Boot and the
goal loop run as before. The only-this run (`session-probe-now`) is the owner's own go for the session probe and the model rows
in that one run and works with both switches off."""
from __future__ import annotations

NAMES = ("session_probe", "model_rows", "seed_goal", "seed_queue")
MODE_NAME = "shared_sessions"  # G-0390 (Q-1146): not a spend switch: the owner's choice of the session design. Off (the default): every agent name has its own session. On: one session per CLI.
MODE_ENV = "UMWAYI_SHARED_SESSIONS"
LIMITS_NAME = "limits_paused"  # G-0396 (owner 2026-12-21): ON by default while the owner tests. On: the Boot daily ceiling is counted and printed, not enforced. Off: the limits are back.
LIMITS_ENV = "UMWAYI_LIMITS_PAUSED"
JUDGE_NAME = "judge_probe"  # G-0417 (owner 2026-12-21): the judge probe. Not a spend switch of the four: it runs in every only-this run by itself (no owner step), in a normal slice only when its flag file is on.
JUDGE_ENV = "UMWAYI_JUDGE_PROBE"
ACP_ENV = "UMWAYI_ACP_PROBE"  # G-0423: the ACP probe (session/load of OpenCode): an only-this run runs it unless this says 0
NEEDS_YOU_NAME = "needs_you_panel"  # G-0439 (owner 2026-12-22): ON by default. On: the panel answers the needs you list before the owner (umwayi/needsyou.py). Off: every wait goes to the owner.
NEEDS_YOU_ENV = "UMWAYI_NEEDS_YOU_PANEL"  # the container sets 1 or 0 for the driver child; the word 0 is always off, 1 always on
ALL_NAMES = NAMES + (MODE_NAME, LIMITS_NAME, JUDGE_NAME, NEEDS_YOU_NAME)  # what the owner's `switch` command accepts
LINE_NEEDS_YOU_ON = ("Switch: needs_you_panel on (the panel answers the needs you list before the owner; "
                     "turn off with: python3 -m deploy.container switch %s needs_you_panel off)")
LINE_NEEDS_YOU_OFF = ("Switch: needs_you_panel off (every wait on the needs you list goes to the owner; "
                      "turn on with: python3 -m deploy.container switch %s needs_you_panel on)")
LINE_LIMITS_ON = ("Switch: limits_paused on (the Boot daily ceiling is counted and printed, not enforced, while the owner tests; "
                  "return the limits with: python3 -m deploy.container switch %s limits_paused off)")
LINE_MODE_ON = ("Switch: shared_sessions on (one session per CLI, shared by every agent name of it; "
                "turn off with: python3 -m deploy.container switch %s shared_sessions off)")

ENV = {"session_probe": "UMWAYI_SESSION_PROBE", "model_rows": "UMWAYI_MODEL_ROWS",
       "seed_goal": "UMWAYI_SEED_GOAL", "seed_queue": "UMWAYI_SEED_QUEUE"}
FLAG_PREFIX = "SWITCH_"
LINE = "Switch: %s %s (would spend up to %d requests a slice; turn on with: python3 -m deploy.container switch %s %s on)"
LINE_ON = "Switch: %s on (spends up to %d requests a slice; turn off with: python3 -m deploy.container switch %s %s off)"


def flag_name(name) -> str:
    return FLAG_PREFIX + str(name).upper()


def mode_is_on(environ, flags) -> bool:
    """G-0390: the shared design is on with the word `1` in its environment variable or with its flag file. The word `0` does
    not force it off (the environment can only turn it on); no flag means the per agent design, the default."""
    if str((environ or {}).get(MODE_ENV, "")).strip() == "1":
        return True
    return MODE_NAME in (flags or ())


def judge_is_on(environ, flags, only=False) -> bool:
    """G-0417: the judge probe runs in an only-this run (the owner's go for probes) unless its environment variable says `0`; in a normal
    slice only with the word `1` or its flag file. The word `0` is always off."""
    word = str((environ or {}).get(JUDGE_ENV, "")).strip()
    if word == "0":
        return False
    if word == "1" or bool(only):
        return True
    return JUDGE_NAME in (flags or ())


def needs_you_is_on(environ, word) -> bool:
    """G-0439: the needs you panel is on by default. The environment word `0` is off and `1` is on; else the flag word of the file next
    to the snapshots: `off` is off, no file or any other word is on."""
    env = str((environ or {}).get(NEEDS_YOU_ENV, "")).strip()
    if env in ("0", "1"):
        return env == "1"
    return str(word or "").strip() != "off"


def acp_is_on(environ, only=False) -> bool:
    """G-0423: the ACP probe runs in an only-this run unless its environment variable says `0`; in a normal slice never (no flag file:
    it is a probe, not a switch)."""
    word = str((environ or {}).get(ACP_ENV, "")).strip()
    return word != "0" and bool(only)


LIMITS_DAYS = 3  # G-0399 (Q-1148, guide G-0356 point 1): the pause turns itself off after this many days from the day it was set
LIMITS_MAX_DAYS = 14  # UMWAYI_LIMITS_PAUSED_UNTIL may name a date, never one more than this many days after the day it was set
LIMITS_UNTIL_ENV = "UMWAYI_LIMITS_PAUSED_UNTIL"
LINE_LIMITS_ENDED = ("LIMITS PAUSE ENDED: the pause ran its %d days, so the limits are back; "
                     "pause them again with: python3 -m deploy.container switch %s limits_paused on")
FIRST_LIMITS = "LIMITS PAUSED until %s"  # shown in the first line of every slice while the pause holds (the last day of the pause)


def _day(text):
    """A date from YYYY-MM-DD, or None."""
    import datetime
    try:
        return datetime.date.fromisoformat(str(text).strip()) if len(str(text).strip()) == 10 else None
    except (TypeError, ValueError):
        return None


def limits_parse(word):
    """G-0399: the flag word is `off`, `on`, or `on YYYY-MM-DD` (the day the owner set it). Returns (kind, day), kind `on`, `off` or
    `none` (no file: the default, which is on and starts today) and day a date or None."""
    parts = str(word or "").split()
    if not parts:
        return "none", None
    if parts[0] == "off":
        return "off", None
    return "on", _day(parts[1]) if len(parts) > 1 else None


def limits_state(environ, word, today):
    """G-0399: the pause for one slice, from the environment, the flag word and today (a date). Returns a dict: `paused` (bool),
    `until` (the last day of the pause, a date, or None), `ended` (True only on the slice where the days ran out), `set_day` (the
    day to write into the flag file when it has none, or None). The environment word `0` is off and `1` is on, both without a
    file; `UMWAYI_LIMITS_PAUSED_UNTIL` may name a last day, never later than LIMITS_MAX_DAYS after the day it was set."""
    import datetime
    env = str((environ or {}).get(LIMITS_ENV, "")).strip()
    kind, day = limits_parse(word)
    set_day = None
    if kind in ("none", "on") and day is None:
        day = today
        set_day = today
    if env == "0":
        return {"paused": False, "until": None, "ended": False, "set_day": None}
    if env != "1" and kind == "off":
        return {"paused": False, "until": None, "ended": False, "set_day": None}
    base = day if day is not None else today
    until = base + datetime.timedelta(days=LIMITS_DAYS - 1)
    asked = _day((environ or {}).get(LIMITS_UNTIL_ENV))
    if asked is not None:
        until = min(asked, base + datetime.timedelta(days=LIMITS_MAX_DAYS))
    if env == "1" or today <= until:
        return {"paused": True, "until": until, "ended": False, "set_day": set_day}
    return {"paused": False, "until": until, "ended": True, "set_day": None}


def limits_paused(environ, word, today=None) -> bool:
    """G-0396, G-0399: True while the pause holds. `0` in the environment is off, `1` is on, else the flag word of the file next to the
    snapshots: `off` is off, no file or `on` is on for LIMITS_DAYS days from the day it was set (the first slice that saw it)."""
    import datetime
    return limits_state(environ, word, today or datetime.date.today())["paused"]


def is_on(name, environ, flags) -> bool:
    """`flags` is the set of switch names whose flag file exists. Unknown names are off."""
    if name not in NAMES:
        return False
    word = str((environ or {}).get(ENV[name], "")).strip()
    if word == "0":
        return False
    if word == "1":
        return True
    return name in (flags or ())


QUEUE_STARTS = 10  # deploy/seedqueue.MAX_ROWS (a test keeps the two equal; umwayi/ imports no deploy)


def requests(name, helpers=0) -> int:
    """The most requests one slice of this step spends, computed from the limits in the code. `helpers` is how many CLIs
    the session probe may reach: one probe turn each, and a new session adds the orientation turn."""
    from umwayi import modelrows
    if name == "session_probe":
        return 2 * max(0, int(helpers))
    if name == "model_rows":
        return modelrows.MAX_ROWS_PER_SLICE  # one turn per row; a row is tried at most twice a day
    if name == "seed_goal":
        return 1  # one grow pass
    if name == "seed_queue":
        return QUEUE_STARTS  # up to ten `goal next` starts
    return 0


def say_once(said, out, text) -> bool:
    """G-0674b (e2e31 F8): `out(text)` unless `said` (a set kept for one pass) holds it already; True when it was said. A switch line is shown
    once per pass, as a CI log shows a repeated step once, and as journald drops a message it has just stored."""
    if text in said:
        return False
    said.add(text)
    out(text)
    return True


def line(name, on, project_id, helpers=0) -> str:
    n = requests(name, helpers)
    if on:
        return LINE_ON % (name, n, project_id, name)
    return LINE % (name, "off", n, project_id, name)


SPENT_ENV_SESSION, SPENT_ENV_ROWS = "UMWAYI_SPENT_SESSION", "UMWAYI_SPENT_ROWS"  # the container tells the driver child what it measured (numbers only)
SPENT_LINE = "Spent: session_probe %d requests, model_rows %d, seed_goal %d, seed_queue %d (measured this slice)"


def _count(value) -> int:
    try:
        return max(0, int(value)) if not isinstance(value, bool) and float(value) == int(value) else 0
    except (TypeError, ValueError, OverflowError):
        return 0


def spent_line(session_probe, model_rows, seed_goal, seed_queue) -> str:
    """G-0376 (guide G-0347 point 4): the MEASURED requests of each step in this slice, not the ceiling of `requests`. A turn of
    the session probe (the probe turn, the orientation turn, a retry), a model row turn, a warm turn or the grow pass of a seeded
    main goal, and a `goal next` start each count one. The turns inside a started goal are the goal's own and the budget governor
    counts them. A number that is not a whole number counts zero."""
    return SPENT_LINE % (_count(session_probe), _count(model_rows), _count(seed_goal), _count(seed_queue))

FIRST_LINE = "Switches: %s"
EXPECTED_LINE = "Expected requests this run (ceiling): up to %d session probe turns and %d model row turns"
CEILING_LINE = "Session probe ceiling: up to %d turns for %d helpers (at most %d each, counted from the helper names of this project)"  # G-0382 (Q-1098)
REFRESH_LINE = ("Orientation refresh: due after %d turns or %d days, it rides in the turn's own prompt and adds no request to the ceiling "
                "(a new session takes one extra turn, which the ceiling counts)")  # G-0383 (Q-1108, guide G-0352 point 5)
TURNS_PER_HELPER = 5  # an only-this run tries each helper once; the most one can take (G-0381, Q-1088): a muse record tries two folders, drops
# the session and creates it again, then the orientation turn and a plain turn; copilot, vibe: resume, create, the retry without optional flags, a fresh turn, orientation


def first_line(states, until=None) -> str:
    """G-0379 (guide G-0348 point 5): the state of all four switches, the FIRST line of every slice, so the owner sees them each
    time. Names and the words on and off only."""
    words = ["%s %s" % (name, "on" if (states or {}).get(name) is True else "off") for name in NAMES]
    if (states or {}).get(LIMITS_NAME) is True:  # G-0396: shown while the limits are paused
        words.append(FIRST_LIMITS % until if until else "%s on" % LIMITS_NAME)  # G-0399: LIMITS PAUSED until DATE
    if (states or {}).get(MODE_NAME) is True:  # G-0390: shown only when on, so the line is as before while the shared design runs
        words.append("%s on" % MODE_NAME)
    if (states or {}).get(NEEDS_YOU_NAME) is False:  # G-0671 (e2e31 F8): on is the default and stays as before; an owner who turned it off sees it here too
        words.append("%s off" % NEEDS_YOU_NAME)
    return FIRST_LINE % ", ".join(words)


CREATES_TEXT = ", up to %d session creates (one per agent name, per_agent mode)"
CREATES_LINE = ("Session creates: up to %d this run, one per agent name (per_agent mode); a tester no longer shares the builder's session")


def creates_text(count, per_agent) -> str:
    """G-0399 (Q-1152, guide G-0356 point 5): the most new sessions a run can open in the per agent design, one for each agent name. Empty
    in the shared design (one per CLI, counted by the probe ceiling) and when the count is not a positive whole number."""
    if not per_agent or isinstance(count, bool) or not isinstance(count, int) or count <= 0:
        return ""
    return CREATES_TEXT % count


def expected_line(helpers, creates=0, per_agent=False) -> str:
    """G-0379 (guide G-0348 point 4, G-0349 point 2): printed BEFORE an only-this run starts. The ceiling of its requests from the
    limits in the code: every helper at most TURNS_PER_HELPER turns, and one turn for every model row (an only-this run probes
    them all; the row lists are the static ones, so opencode counts its static list, a longer live list adds rows)."""
    from umwayi import modelrows
    rows = sum(len(modelrows.rows(cli)) for cli in modelrows.ORDER)
    return EXPECTED_LINE % (TURNS_PER_HELPER * max(0, int(helpers)), rows) + creates_text(creates, per_agent)
