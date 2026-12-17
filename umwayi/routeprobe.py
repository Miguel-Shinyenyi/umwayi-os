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
import selectors
import shutil
import signal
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


class _Done:
    def __init__(self, returncode, stdout):
        self.returncode = returncode
        self.stdout = stdout


def _kill(proc) -> None:
    try:
        os.killpg(proc.pid, signal.SIGKILL)
    except (OSError, ProcessLookupError):
        try:
            proc.kill()
        except OSError:
            pass


def run_capped(argv, cwd=None, env=None, stdin=None, stdout=None, stderr=None, timeout=TIMEOUT_S):
    """Run argv and read its output with a limit (G-0308 point 2). The child gets its own process group. At MAX_OUT
    bytes, or at the time limit, the whole group is killed, so a program that never stops writing cannot fill memory.
    Returns an object with returncode and stdout (at most MAX_OUT bytes); raises subprocess.TimeoutExpired with the
    bytes read so far at the time limit. A cut at the cap is reported by stdout being exactly MAX_OUT bytes long."""
    proc = subprocess.Popen(argv, cwd=cwd, env=env, stdin=stdin, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                            start_new_session=True)
    chunks = []
    total = 0
    deadline = time.monotonic() + timeout
    sel = selectors.DefaultSelector()
    sel.register(proc.stdout, selectors.EVENT_READ)
    try:
        while True:
            left = deadline - time.monotonic()
            if left <= 0:
                _kill(proc)
                proc.wait()
                raise subprocess.TimeoutExpired(argv, timeout, output=b"".join(chunks))
            if not sel.select(min(left, 0.5)):
                if proc.poll() is not None:
                    break
                continue
            data = os.read(proc.stdout.fileno(), 65536)
            if not data:
                break
            room = MAX_OUT - total
            chunks.append(data[:room])
            total += min(len(data), room)
            if total >= MAX_OUT:
                _kill(proc)
                break
    finally:
        sel.close()
        try:
            proc.stdout.close()
        except OSError:
            pass
    proc.wait()
    return _Done(proc.returncode, b"".join(chunks))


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
    data["probes"][name] = routetable.stamp(rec, routetable.get(name))
    tmp = path.with_suffix(".tmp")
    fd = os.open(str(tmp), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    try:
        os.write(fd, (json.dumps(data, indent=2, sort_keys=True) + "\n").encode("utf-8"))
    finally:
        os.close(fd)
    os.replace(str(tmp), str(path))


def _attempt(route, exe, model, run):
    """One run of the route with one candidate model. (code, text, timed_out, seconds, ok_start). ok_start False means
    the program could not start at all."""
    env = {k: os.environ[k] for k in ENV_KEEP if k in os.environ}
    scratch = _scratch()
    started = time.monotonic()
    timed_out = False
    code = None
    text = ""
    argv = routetable.command_argv(route, exe, model, PROMPT)
    try:
        cp = run(argv, cwd=str(scratch), env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                 stderr=subprocess.STDOUT, timeout=TIMEOUT_S)
        code = cp.returncode
        text = (cp.stdout or b"")[:MAX_OUT].decode("utf-8", "replace")
    except subprocess.TimeoutExpired as e:
        timed_out = True
        text = ((e.stdout or b"") if isinstance(e.stdout, (bytes, bytearray)) else b"")[:MAX_OUT].decode("utf-8", "replace")
    except OSError:
        return None, "", False, 0.0, False
    finally:
        shutil.rmtree(scratch, ignore_errors=True)
    return code, text, timed_out, round(time.monotonic() - started, 1), True


def _record_of(route, code, text, timed_out, seconds, now):
    signin = "unknown"
    if SIGNIN.search(text):
        signin = "no"
    elif code == 0:
        signin = "yes"
    return {
        "ran": True,
        "exit_code": code,
        "timed_out": timed_out,
        "output_shape": _shape(text),
        "output_chars": len(text),
        "needs_terminal": bool(timed_out or TTY.search(text)),
        "signin_enough": signin,
        "limit_signal_seen": _limit(route, code, text),
        "seconds": seconds,
        "when": now if isinstance(now, str) else time.strftime("%Y-%m-%d", time.gmtime()),
    }


def _summary(name, rec):
    return ("agent probe: %s: exit %s, output %s (%d chars), terminal needed: %s, sign-in enough: %s, limit signal seen: %s."
            % (name, "none" if rec["exit_code"] is None else rec["exit_code"], rec["output_shape"], rec["output_chars"],
               "yes" if rec["needs_terminal"] else "no", rec["signin_enough"], "yes" if rec["limit_signal_seen"] else "no"))


def _precheck(name):
    """(route, exe, Out or None). An Out means stop with it."""
    if routetable.validate():
        return None, None, Out(3, ["agent probe: the route table is not valid. Nothing was run."])
    route = routetable.get(name)
    if route is None:
        return None, None, Out(64, [FIXED_UNKNOWN % (name if isinstance(name, str) and NAME_OK(name) else "that word")])
    if route.modal_step:
        return None, None, Out(3, [FIXED_MODAL % name])
    exe = shutil.which(route.command)
    if exe is None:
        return None, None, Out(3, [FIXED_MISSING % (name, route.command)])
    return route, exe, None


def probe(root, name, now=None, run=run_capped) -> Out:
    """Probe one route. Code 0: a probe was recorded. 3: nothing was run. 64: not a route name."""
    route, exe, stop = _precheck(name)
    if stop is not None:
        return stop
    code, text, timed_out, seconds, started = _attempt(route, exe, None, run)
    if not started:
        return Out(3, [FIXED_MISSING % (name, route.command)])
    rec = _record_of(route, code, text, timed_out, seconds, now)
    _write(root, name, rec)
    return Out(0, [_summary(name, rec), "Recorded in .umwayi/probes.json. " + FIXED_DISABLED % name])


MAX_ATTEMPTS = 4


def sweep(root, name, now=None, run=run_capped) -> Out:
    """Try the route's candidate models in order, cheapest first, at medium effort, and stop at the first that exits 0
    with a one line answer: that is the working model. All attempts are recorded (model, effort, exit code, shape,
    limit signal, seconds), never any output text. `free` is always `unknown`: a probe cannot know a price."""
    route, exe, stop = _precheck(name)
    if stop is not None:
        return stop
    attempts = []
    working = None
    last = None
    for model in route.candidates[:MAX_ATTEMPTS]:
        code, text, timed_out, seconds, started = _attempt(route, exe, model, run)
        if not started:
            return Out(3, [FIXED_MISSING % (name, route.command)])
        rec = _record_of(route, code, text, timed_out, seconds, now)
        last = rec
        effort = route.effort if route.effort_flag and not (route.effort_in_name and model is not None) else (
            "in the model name" if route.effort_in_name and model is not None else "none")
        attempts.append({"model": model if model is not None else "default", "effort": effort,
                         "exit_code": code, "timed_out": timed_out, "output_shape": rec["output_shape"],
                         "limit_signal_seen": rec["limit_signal_seen"], "seconds": seconds})
        if code == 0 and not timed_out and rec["output_shape"] == "one line":
            working = attempts[-1]["model"]
            break
    rec = dict(last)
    rec["sweep"] = {"attempts": attempts, "working_model": working, "free": "unknown"}
    _write(root, name, rec)
    if working is None:
        line = "agent probe: %s: sweep tried %d model(s) at medium effort, none answered with one line. Free: unknown." % (
            name, len(attempts))
    else:
        line = "agent probe: %s: sweep tried %d model(s), working model %s at medium effort. Free: unknown (the owner confirms it from the plan)." % (
            name, len(attempts), working)
    return Out(0, [line, "Recorded in .umwayi/probes.json. " + FIXED_DISABLED % name])


def NAME_OK(word) -> bool:
    return bool(routetable.NAME_RE.fullmatch(word))
