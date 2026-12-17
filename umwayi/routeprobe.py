"""G-0304 PR 1: `umwayi agent probe NAME`.

One tiny read-only prompt to one route, in an empty scratch folder under $TMPDIR/.umwayi, with a time cap and an
output cap. It records what happened to `.umwayi/probes.json`: exit code, output shape, whether it needed a
terminal, whether the sign-in was enough. The output text is never stored or printed, only its shape and
length, so a key a CLI echoes cannot reach a file or a line. The child gets a short environment (PATH, HOME,
LANG, TERM, TMPDIR); no key variable of this process passes.

A probe never enables a route. The owner's acceptance line does that (routetable.enabled).
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import tempfile
import time
from pathlib import Path

from umwayi import routetable

PROMPT = "Reply with the single word: ready"
TIMEOUT_S = 60
MAX_OUT = 64 * 1024
ENV_KEEP = ("PATH", "HOME", "LANG", "TERM", "TMPDIR")
SIGNIN = re.compile(r"(?i)(sign.?in|log.?in|authenticate|not authenticated|unauthori[sz]ed|api key|\b401\b|\b403\b)")
TTY = re.compile(r"(?i)(not a tty|not a terminal|stdin is not|requires? a terminal|interactive (mode|terminal))")

FIXED_MISSING = "agent probe: %s: the program %s was not found on this machine. Nothing was run."
FIXED_MODAL = "agent probe: %s: this route runs on Modal and is not probed until the Modal step. Nothing was run."
FIXED_UNKNOWN = "agent probe: %s is not a route name. Nothing was run."
FIXED_DISABLED = ("The route stays disabled until the owner adds the line `accept %s` to "
                  ".umwayi/routes-accepted.txt.")


class Out:
    def __init__(self, code, lines):
        self.code = code
        self.lines = lines


def _scratch():
    base = Path(os.environ.get("TMPDIR") or tempfile.gettempdir()) / ".umwayi"
    base.mkdir(parents=True, exist_ok=True)
    return Path(tempfile.mkdtemp(prefix="probe-", dir=str(base)))


def _shape(text: str) -> str:
    s = text.strip()
    if not s:
        return "empty"
    try:
        json.loads(s)
        return "json"
    except ValueError:
        pass
    return "one line" if "\n" not in s else "many lines"


def _limit(route, code, text) -> bool:
    if code in route.limit_exit_codes:
        return True
    return any(re.search(p, text) for p in route.limit_patterns)


def _write(root, name, rec):
    path = Path(root) / routetable.PROBES_FILE
    path.parent.mkdir(parents=True, exist_ok=True)
    data = {"probes": {}}
    try:
        old = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(old, dict) and isinstance(old.get("probes"), dict):
            data = old
    except (OSError, ValueError):
        pass
    data["probes"][name] = rec
    tmp = path.with_suffix(".tmp")
    fd = os.open(str(tmp), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    try:
        os.write(fd, (json.dumps(data, indent=2, sort_keys=True) + "\n").encode("utf-8"))
    finally:
        os.close(fd)
    os.replace(str(tmp), str(path))


def probe(root, name, now=None, run=subprocess.run) -> Out:
    """Probe one route. Code 0: a probe was recorded. 3: nothing was run. 64: not a route name."""
    if routetable.validate():
        return Out(3, ["agent probe: the route table is not valid. Nothing was run."])
    route = routetable.get(name)
    if route is None:
        return Out(64, [FIXED_UNKNOWN % (name if isinstance(name, str) and NAME_OK(name) else "that word")])
    if route.modal_step:
        return Out(3, [FIXED_MODAL % name])
    exe = shutil.which(route.command)
    if exe is None:
        return Out(3, [FIXED_MISSING % (name, route.command)])
    env = {k: os.environ[k] for k in ENV_KEEP if k in os.environ}
    scratch = _scratch()
    started = time.monotonic()
    timed_out = False
    code = None
    text = ""
    try:
        cp = run([exe] + list(route.noninteractive) + [PROMPT], cwd=str(scratch), env=env,
                 stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=TIMEOUT_S)
        code = cp.returncode
        text = (cp.stdout or b"")[:MAX_OUT].decode("utf-8", "replace")
    except subprocess.TimeoutExpired as e:
        timed_out = True
        text = ((e.stdout or b"") if isinstance(e.stdout, (bytes, bytearray)) else b"")[:MAX_OUT].decode("utf-8", "replace")
    except OSError:
        shutil.rmtree(scratch, ignore_errors=True)
        return Out(3, [FIXED_MISSING % (name, route.command)])
    finally:
        shutil.rmtree(scratch, ignore_errors=True)
    signin = "unknown"
    if SIGNIN.search(text):
        signin = "no"
    elif code == 0:
        signin = "yes"
    rec = {
        "ran": True,
        "exit_code": code,
        "timed_out": timed_out,
        "output_shape": _shape(text),
        "output_chars": len(text),
        "needs_terminal": bool(timed_out or TTY.search(text)),
        "signin_enough": signin,
        "limit_signal_seen": _limit(route, code, text),
        "seconds": round(time.monotonic() - started, 1),
        "when": now if isinstance(now, str) else time.strftime("%Y-%m-%d", time.gmtime()),
    }
    _write(root, name, rec)
    lines = ["agent probe: %s: exit %s, output %s (%d chars), terminal needed: %s, sign-in enough: %s, limit signal seen: %s."
             % (name, "none" if code is None else code, rec["output_shape"], rec["output_chars"],
                "yes" if rec["needs_terminal"] else "no", signin, "yes" if rec["limit_signal_seen"] else "no"),
             "Recorded in .umwayi/probes.json. " + FIXED_DISABLED % name]
    return Out(0, lines)


def NAME_OK(word) -> bool:
    return bool(routetable.NAME_RE.fullmatch(word))
