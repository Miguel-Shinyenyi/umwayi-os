"""G-0375 (guide G-0345 point 1, G-0346 point 4): one switch for each step of a slice that spends the owner's subscription
requests, which the budget governor does not count. Pure rules and fixed lines; it starts no program and reads no network.

A switch is OFF unless the owner turned it on. Three ways, in this order: the word `0` in the step's environment variable is
always off; the word `1` is on (local runs); otherwise the flag file `SWITCH_<NAME>` next to the snapshots is on (the owner
writes it with `python3 -m deploy.container switch PROJECT NAME on`). A switch that is off changes nothing else: Boot and the
goal loop run as before. The only-this run (`session-probe-now`) is the owner's own go for the session probe and the model rows
in that one run and works with both switches off."""
from __future__ import annotations

NAMES = ("session_probe", "model_rows", "seed_goal", "seed_queue")
ENV = {"session_probe": "UMWAYI_SESSION_PROBE", "model_rows": "UMWAYI_MODEL_ROWS",
       "seed_goal": "UMWAYI_SEED_GOAL", "seed_queue": "UMWAYI_SEED_QUEUE"}
FLAG_PREFIX = "SWITCH_"
LINE = "Switch: %s %s (would spend up to %d requests a slice; turn on with: python3 -m deploy.container switch %s %s on)"
LINE_ON = "Switch: %s on (spends up to %d requests a slice; turn off with: python3 -m deploy.container switch %s %s off)"


def flag_name(name) -> str:
    return FLAG_PREFIX + str(name).upper()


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
