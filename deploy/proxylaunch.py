"""G-0560: start and stop the Bedrock credential proxy (deploy/bedrockproxy.py) around a harness run.

The container runs this as ROOT (it is the process that later starts the driver as the project user with `runuser`). The proxy is a child of this
process, so it runs as root too. What that gives, and what it does not:
  * the real credential is read by the proxy from the login folder of the Volume (root only), never copied into the project user's home;
  * the usage file and the stop file are in a folder made by `tempfile.mkdtemp` (mode 0700, owned by root): the project user cannot read or change them;
  * the project user cannot read the memory or the environment of a root process;
  * the local token goes to the proxy by its standard input, never by argument; it goes to the driver as an environment word.
If this code runs as the project user (no root), the proxy is the project user's own process and the separation is gone: `separated()` says so and the
doc says so. The caller decides whether to refuse then (`require_root`).

The tests pass a fake `popen`; nothing here opens a socket itself."""
from __future__ import annotations

import contextlib
import os
import secrets
import subprocess
import sys
import tempfile
import threading

from deploy import bedrockproxy
from umwayi import proxyaccess

START_TIMEOUT_S = 20
PROBLEM = "Bedrock harness: the credential proxy could not be started"


class ProxyUnavailable(Exception):
    """A fixed line; never a path or a value."""


def separated(getuid=os.getuid) -> bool:
    """True when the launcher runs as root (uid 0), so the proxy is a process the project user cannot read."""
    return getuid() == 0


def _read_line(stream, timeout_s):
    box = []
    t = threading.Thread(target=lambda: box.append(stream.readline()), daemon=True)
    t.start()
    t.join(timeout_s)
    return box[0] if box else ""


@contextlib.contextmanager
def running(login_dir, profile=None, max_calls=bedrockproxy.SLICE_CALLS, run_calls=bedrockproxy.RUN_CALLS, stop_line=None, popen=subprocess.Popen, make_token=lambda: secrets.token_urlsafe(24),
            workdir=None, timeout_s=START_TIMEOUT_S, require_root=False, getuid=os.getuid, owner=None, chown=os.chown):
    """Start the proxy, yield `{"env": {URL_ENV, TOKEN_ENV}, "usage_file": path}` and stop it on every way out. Raises ProxyUnavailable (fixed line) when
    `login_dir` is None, the root is required and the launcher is not root, the program does not start, or its first line is not the fixed line.
    `stop_line` (text) goes into the stop file: the proxy then refuses every call (the 5 percent stop)."""
    if not login_dir:
        raise ProxyUnavailable(PROBLEM)
    if require_root and not separated(getuid):
        raise ProxyUnavailable(PROBLEM + " (not root: no separation)")
    folder = workdir or tempfile.mkdtemp(prefix="umwayi-proxy-")
    os.chmod(folder, 0o700)
    usage, stop = os.path.join(folder, "usage.jsonl"), os.path.join(folder, "stop.txt")
    pub = tempfile.mkdtemp(prefix="umwayi-tokens-")  # G-0687e (R1-27): the one folder the project user may read: the token total of each run word, nothing else
    os.chmod(pub, 0o755)
    if owner and separated(getuid):  # G-0691b (guide ask 5): the proxy is root and the run is the project user, so only that user (and root) may enter the folder
        try:
            chown(pub, owner[0], owner[1])
            os.chmod(pub, 0o700)
        except OSError:
            os.chmod(pub, 0o755)  # a user that cannot own the folder: keep it readable so the run can still read its total
    tokens = os.path.join(pub, "tokens.json")
    if stop_line:
        fd = os.open(stop, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(str(stop_line)[:300])
    token = make_token()
    argv = [sys.executable, "-B", "-m", "deploy.bedrockproxy", "--credentials-dir", os.fspath(login_dir), "--usage-file", usage,
            "--stop-file", stop, "--tokens-file", tokens, "--max-calls", str(int(max_calls)), "--run-calls", str(int(run_calls))] + (["--profile", profile] if profile else [])
    proc = None
    try:
        try:
            proc = popen(argv, stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, close_fds=True)
            proc.stdin.write(token + "\n")
            proc.stdin.flush()
            line = _read_line(proc.stdout, timeout_s)
        except OSError:
            raise ProxyUnavailable(PROBLEM) from None
        m = bedrockproxy.LISTEN_RE.fullmatch(line or "")
        if not m:
            raise ProxyUnavailable(PROBLEM)
        yield {"env": {proxyaccess.URL_ENV: f"http://127.0.0.1:{int(m.group(1))}", proxyaccess.TOKEN_ENV: token}, "usage_file": usage,
               "stop_file": stop, "tokens_file": tokens, "slice_cap": int(max_calls), "run_cap": int(run_calls), "token": token}
    finally:
        for name in (tokens, tokens + ".tmp"):
            with contextlib.suppress(OSError):
                os.remove(name)
        with contextlib.suppress(OSError):
            os.rmdir(pub)
        if proc is not None:
            try:
                proc.terminate()
                proc.wait(timeout=10)
            except Exception:  # noqa: BLE001  a proxy that will not stop is killed
                try:
                    proc.kill()
                except Exception:  # noqa: BLE001
                    pass
        if workdir is None:
            for name in (usage, stop):
                with contextlib.suppress(OSError):
                    os.remove(name)
            with contextlib.suppress(OSError):
                os.rmdir(folder)


def run_token(info, run_id=None) -> dict:
    """G-0566: the token of ONE harness run and its call cap. `{"token": "TOKEN~RUN", "run": "RUN", "cap": N}`. No message goes to the proxy: it counts the
    calls of each run word by itself (`bedrockproxy.reserve_call`), so a new word is a new run with `info["run_cap"]` calls. `run_id` is the run id of
    umwayi (letters, digits, `_`, `-`; cut to 40); with none, a random word. The harness gets `token` where it got the slice token (the path word), and
    `agents.py` is the one place that knows where a run starts: it must call this once per harness run and put `token` into the proxy URL path. A harness
    that makes up its own run words is still held by the slice cap (`info["slice_cap"]`) and by `bedrockproxy.MAX_RUNS`."""
    word = "".join(c for c in str(run_id or "") if c.isalnum() or c in "_-")[:40] or secrets.token_hex(8)
    return {"token": info["token"] + bedrockproxy.RUN_SEP + word, "run": word, "cap": info["run_cap"]}


def usage_by_model(usage_file) -> dict:
    """G-0566: `{model: (calls, bytes in, bytes out)}` from the usage file. A missing file or a bad line adds nothing."""
    import json
    out = {}
    try:
        with open(usage_file, "r", encoding="utf-8") as f:
            for text in f:
                try:
                    row = json.loads(text)
                    c, i, o = out.get(str(row["model"]), (0, 0, 0))
                    out[str(row["model"])] = (c + 1, i + int(row["bytes_in"]), o + int(row["bytes_out"]))
                except (ValueError, KeyError, TypeError):
                    continue
    except OSError:
        return {}
    return out


def usage_totals(usage_file):
    """`(calls, bytes in, bytes out)` read from the usage file, for the credit stop as a cross check. A missing or unreadable file gives (0, 0, 0).
    A bad line is skipped."""
    import json
    calls = n_in = n_out = 0
    try:
        with open(usage_file, "r", encoding="utf-8") as f:
            for text in f:
                try:
                    row = json.loads(text)
                    calls, n_in, n_out = calls + 1, n_in + int(row["bytes_in"]), n_out + int(row["bytes_out"])
                except (ValueError, KeyError, TypeError):
                    continue
    except OSError:
        return 0, 0, 0
    return calls, n_in, n_out
