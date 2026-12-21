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
ALL_NAMES = NAMES + (MODE_NAME, LIMITS_NAME)  # what the owner's `switch` command accepts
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


def limits_paused(environ, word) -> bool:
    """G-0396: True unless the owner turned it off. `0` in the environment is off, `1` is on, else `word` (the content of the
    flag file next to the snapshots: `off` is off, anything else or no file is on, the default while the owner tests)."""
    env = str((environ or {}).get(LIMITS_ENV, "")).strip()
    if env in ("0", "1"):
        return env == "1"
    return str(word or "").strip() != "off"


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


def first_line(states) -> str:
    """G-0379 (guide G-0348 point 5): the state of all four switches, the FIRST line of every slice, so the owner sees them each
    time. Names and the words on and off only."""
    words = ["%s %s" % (name, "on" if (states or {}).get(name) is True else "off") for name in NAMES]
    if (states or {}).get(LIMITS_NAME) is True:  # G-0396: shown while the limits are paused
        words.append("%s on" % LIMITS_NAME)
    if (states or {}).get(MODE_NAME) is True:  # G-0390: shown only when on, so the line is as before while the shared design runs
        words.append("%s on" % MODE_NAME)
    return FIRST_LINE % ", ".join(words)


def expected_line(helpers) -> str:
    """G-0379 (guide G-0348 point 4, G-0349 point 2): printed BEFORE an only-this run starts. The ceiling of its requests from the
    limits in the code: every helper at most TURNS_PER_HELPER turns, and one turn for every model row (an only-this run probes
    them all; the row lists are the static ones, so opencode counts its static list, a longer live list adds rows)."""
    from umwayi import modelrows
    rows = sum(len(modelrows.rows(cli)) for cli in modelrows.ORDER)
    return EXPECTED_LINE % (TURNS_PER_HELPER * max(0, int(helpers)), rows)
