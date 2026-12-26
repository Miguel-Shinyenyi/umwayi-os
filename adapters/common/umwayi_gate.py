"""Shared adapter code (layer 9): a platform tool call in, an allow, deny or ask out.

Three steps, used by every adapter:

  1. tool_action(): turn one tool call into the action JSON that `umwayi check` reads.
  2. run_check():   run `umwayi check - --json` as a child process, with a timeout.
  3. decide():      turn what the child said into "allow", "deny" or "ask".

Fail closed: "allow" only for exit 0 with a well formed JSON answer of Yes,
rules_ok true and kill_switch "off". "ask" only for exit 3 with a well formed
answer of Ask me first, rules_ok true and kill_switch "off". Everything else,
including a timeout, bad output, a child that cannot start, the kill switch
being on or unknown, or any exception, is "deny".

The kill switch is checked twice: `umwayi check --kill-switch` answers No while
it is on (and logs that), and decide() refuses anything whose kill_switch field
is not "off".

This module is standard library only, and it never imports the umwayi package:
umwayi runs as a separate process, so a crash on either side cannot turn into
an allow. The core umwayi package never imports adapters either.
"""

from __future__ import annotations

import json
import os
import posixpath
import re
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

ALLOW, DENY, ASK = "allow", "deny", "ask"
MAX_INPUT_BYTES = 1_000_000  # the hook input we are willing to read
DEFAULT_TIMEOUT = 10.0  # seconds for the umwayi check child
MAX_OUTPUT_BYTES = 64 * 1024  # what we read back from the child

_TYPE_PART = re.compile(r"[^a-z0-9]+")
_PLAIN = re.compile(r"^[A-Za-z0-9_.:@/-]{1,64}$")
MAX_TYPE_NAME = 35  # "tool_" + 35 = 40, the longest type umwayi logs

# The fields copied from tool_input into the action, per tool. Only strings are
# copied. Nothing else from tool_input (file contents, edit text, prompts) is sent.
FIELDS = {
    "bash": {"command": "command"},
    "powershell": {"command": "command"},
    "write": {"file_path": "path"},
    "edit": {"file_path": "path"},
    "multiedit": {"file_path": "path"},
    "read": {"file_path": "path"},
    "notebookedit": {"notebook_path": "path"},
    "glob": {"pattern": "pattern", "path": "path"},
    "grep": {"pattern": "pattern", "path": "path"},
    "webfetch": {"url": "url"},
    "websearch": {"query": "query"},
    "agent": {"subagent_type": "subagent_type"},
}


class AdapterError(Exception):
    """The input could not be read safely. The adapter blocks."""


@dataclass(frozen=True)
class CheckResult:
    exit_code: int | None  # None: the child did not finish (timeout, could not start)
    data: dict | None  # the parsed --json output, or None
    problem: str | None  # why the result cannot be trusted, if it cannot


@dataclass(frozen=True)
class Verdict:
    decision: str  # ALLOW, DENY or ASK
    reason: str  # one line, safe to show; never holds the tool input


# ------------------------------------------------------------ 1. the action


def type_for(tool_name: str) -> str:
    """The umwayi action type for a tool name: tool_bash, tool_write, tool_mcp, ...

    MCP tools (Claude Code names them mcp__SERVER__TOOL) all get tool_mcp, with
    the server and tool as fields. A name too long for a type gets tool_long_name,
    which no starter rule allows, so it is Ask me first.
    """
    if tool_name.startswith("mcp__"):
        return "tool_mcp"
    part = _TYPE_PART.sub("_", tool_name.lower()).strip("_")
    if not part:
        return "tool_unknown"
    if len(part) > MAX_TYPE_NAME:
        return "tool_long_name"
    return f"tool_{part}"


MAX_CWD = 4096


def clean_cwd(value) -> str | None:
    """W57: the folder a tool call runs in, from the `cwd` field of the hook input, or None. Only a plain absolute path
    is taken (one leading slash, no '.', '..' or empty part, printable, at most MAX_CWD characters); anything else is
    left out of the action, so a rule that needs it does not match."""
    if not isinstance(value, str) or not value.startswith("/") or value.startswith("//") or len(value) > MAX_CWD:
        return None
    if "\x00" in value or not value.isprintable():
        return None
    body = value.rstrip("/")
    if body and posixpath.normpath(body) != body:
        return None
    return value


def tool_action(platform: str, tool_name, tool_input, extra: dict | None = None) -> dict:
    """The action JSON for one tool call."""
    if not isinstance(tool_name, str) or not tool_name.strip() or len(tool_name) > 200:
        raise AdapterError("the hook input has no usable tool_name")
    if not isinstance(tool_input, dict):
        raise AdapterError("the hook input has no tool_input object")
    action = {"type": type_for(tool_name), "platform": platform, "tool": tool_name}
    if tool_name.startswith("mcp__"):
        parts = tool_name.split("__")
        if len(parts) >= 3:
            action["mcp_server"] = parts[1]
            action["mcp_tool"] = "__".join(parts[2:])
    key = _TYPE_PART.sub("", tool_name.lower())
    for src, dst in FIELDS.get(key, {}).items():
        value = tool_input.get(src)
        if isinstance(value, str):
            action[dst] = value  # never cut: a too large action is refused by umwayi check
    for k, v in (extra or {}).items():
        if isinstance(v, str) and _PLAIN.match(v):
            action[k] = v
    return action


# ------------------------------------------------------- 2. umwayi check


def umwayi_command(root: Path, python: str | None = None) -> list:
    return [python or sys.executable, "-m", "umwayi", "--root", str(root)]


def check_command(root: Path, python: str | None = None, scope: str | None = None) -> list:
    return umwayi_command(root, python) + ["check", "-", "--json", "--kill-switch"] + (["--scope", scope] if scope else [])


def _child_env(umwayi_src: Path | None) -> dict:
    env = dict(os.environ)
    if umwayi_src is not None:
        env["PYTHONPATH"] = os.pathsep.join([str(umwayi_src)] + ([env["PYTHONPATH"]] if env.get("PYTHONPATH") else []))
    return env


def run_broker_check(action: dict, sock: str, run: str, timeout: float = DEFAULT_TIMEOUT) -> CheckResult:
    """W78 step 5: ask the enforcement broker (umwayi/broker.py) in place of `umwayi check`. One connection, one request line,
    one answer line. A hook that was told to use the broker never falls back to `umwayi check`: no answer, a refusal or an
    answer that is not the fixed shape is a block. Never raises. Standard library only; it does not import umwayi."""
    import socket
    try:
        line = (json.dumps({"type": "check", "run": run, "action": action}, separators=(",", ":")) + "\n").encode("utf-8")
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
            s.settimeout(timeout)
            s.connect(sock)
            s.sendall(line)
            buf = b""
            while b"\n" not in buf and len(buf) < 1024:
                chunk = s.recv(1024)
                if not chunk:
                    break
                buf += chunk
        got = json.loads(buf.split(b"\n", 1)[0].decode("utf-8"))
    except Exception:
        return CheckResult(None, None, "the umwayi broker did not answer")
    answer = got.get("answer") if isinstance(got, dict) else None
    if answer not in ("Yes", "No", "Ask me first"):
        return CheckResult(None, None, "the umwayi broker gave an answer that is not a verdict")
    if "why" in got:
        return CheckResult(None, None, f"the umwayi broker refused the request ({str(got['why'])[:30]})")
    rule = got.get("rule")
    code = {"Yes": 0, "No": 2, "Ask me first": 3}[answer]
    return CheckResult(code, {"answer": answer, "rule_id": rule if isinstance(rule, str) else None, "reason": "",
                              "kill_switch": "off", "rules_ok": True}, None)


def run_check(action: dict, root: Path, umwayi_src: Path | None = None,
              timeout: float = DEFAULT_TIMEOUT, python: str | None = None, scope: str | None = None) -> CheckResult:
    """Run `umwayi check - --json --kill-switch` with the action on stdin. Never raises for a child problem.

    An OpenCode `execute` call (Code Mode) is checked as a shell call first, so every No rule on a shell command applies (E37-09). The
    owner's rules.yaml says a Yes rule for the type `tool_execute` allows Code Mode, so when the shell check only asks, the call is checked
    once more under its own type, and a Yes there is kept. A No, or an answer that is not Yes, stays the shell answer."""
    if not (isinstance(action, dict) and action.get("platform") == "opencode" and action.get("tool") == "execute"
            and action.get("type") == "tool_shell"):
        return _run_check_once(action, root, umwayi_src, timeout, python, scope)
    # Dry runs first, then exactly one logbook row for the answer that decides.
    shell = _run_check_once(action, root, umwayi_src, timeout, python, scope, dry=True)
    if shell.exit_code == 3:
        own_action = dict(action, type="tool_execute")
        own = _run_check_once(own_action, root, umwayi_src, timeout, python, scope, dry=True)
        if own.exit_code == 0 and isinstance(own.data, dict) and own.data.get("answer") == "Yes":
            return _run_check_once(own_action, root, umwayi_src, timeout, python, scope)
    return _run_check_once(action, root, umwayi_src, timeout, python, scope)


def _run_check_once(action: dict, root: Path, umwayi_src: Path | None, timeout: float, python: str | None, scope: str | None,
                    dry: bool = False) -> CheckResult:
    env = _child_env(umwayi_src)
    try:
        proc = subprocess.run(
            check_command(root, python, scope) + (["--no-log"] if dry else []),
            input=json.dumps(action).encode("utf-8"),
            capture_output=True,
            timeout=timeout,
            env=env,
            cwd=str(root),
            shell=False,
            check=False,
        )
    except subprocess.TimeoutExpired:
        return CheckResult(None, None, f"umwayi check did not answer within {timeout:g} seconds")
    except OSError:
        return CheckResult(None, None, "umwayi check could not be started")
    if len(proc.stdout) > MAX_OUTPUT_BYTES:
        return CheckResult(proc.returncode, None, "umwayi check printed more than expected")
    try:
        data = json.loads(proc.stdout.decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        return CheckResult(proc.returncode, None, f"umwayi check gave no JSON answer (exit {proc.returncode})")
    if not isinstance(data, dict):
        return CheckResult(proc.returncode, None, "umwayi check gave an answer that is not a JSON object")
    return CheckResult(proc.returncode, data, None)


# ----------------------------------------------------------- 3. the verdict


def _rule(data: dict) -> str:
    rid = data.get("rule_id")
    return f"rule {rid}" if isinstance(rid, str) and _PLAIN.match(rid) else "no rule"


def _text(data: dict) -> str:
    r = data.get("reason")
    if not isinstance(r, str):
        return ""
    r = " ".join(r.split())
    return r if len(r) <= 300 else r[:297] + "..."


# W78 5(d): every refusal a helper reads carries a reason and the allowed next step. The reason is the rule's own text (the
# owner's words, or a fixed one); the step is one of these fixed sentences, chosen by the answer, never by the helper or the rule.
# A rule text that already has the shape (`refused: ... Allowed next: ...`, W78 1B) is left as it is.
NEXT_STEPS = {
    "no": "do not do this; ask the owner to do it, or to change the rule",
    "ask": "do not do this yet; wait for the owner's answer",
    "blocked": "ask the owner to look at the logbook and at rules.yaml",
    # G-0705a (E37-06): a refused chain is not an owner matter; the helper retries the same work in the allowed form, in the same run
    "chain": "one command per call, no && ; | > or cd (you are in the worktree); use read and search tools",
}
# G-0707b (E37-09): an OpenCode `execute` call (Code Mode) is a shell call to the rules, so the chain rule can refuse its JavaScript (`;`, `|`).
# The shell advice does not fit it, so that call is told it is the execute tool and which forms are allowed.
NEXT_STEPS["chain_execute"] = "`execute` code may not chain (&& ; | >): use read and search tools, or one shell command per call"
CHAIN_RULE_WORD = "no-chain"


def _next(step: str, text: str) -> str:
    """`text` with ` Allowed next: STEP.` after it, unless the text has the shape already."""
    if "Allowed next:" in text:
        return text
    return f"{text} Allowed next: {NEXT_STEPS[step]}.".strip()


def decide(result: CheckResult, action: dict | None = None) -> Verdict:
    """Exit 0 allow, exit 2 deny, exit 3 ask; anything else is deny. Fail closed at every step. `action` (optional) only picks the advice text."""
    if result.problem is not None or result.data is None:
        return Verdict(DENY, _next("blocked", f"umwayi: blocked, {result.problem or 'no answer'}."))
    data, code = result.data, result.exit_code
    answer = data.get("answer")
    who = _rule(data)
    text = _text(data)
    if data.get("kill_switch") != "off":
        return Verdict(DENY, _next("blocked", f"umwayi: blocked, the kill switch is on or its state cannot be read. {text}".strip()))
    if data.get("rules_ok") is not True:
        return Verdict(DENY, _next("blocked", f"umwayi: blocked, rules.yaml could not be used. {text}".strip()))
    if code == 2 or answer == "No":
        rid = data.get("rule_id")
        if isinstance(rid, str) and CHAIN_RULE_WORD in rid and _PLAIN.match(rid):  # G-0705a (E37-06): the helper is told the allowed form, not to ask the owner
            step = "chain_execute" if isinstance(action, dict) and action.get("platform") == "opencode" and action.get("tool") == "execute" else "chain"
            return Verdict(DENY, _next(step, f"umwayi: No ({who}). {text}".strip()))
        return Verdict(DENY, _next("no", f"umwayi: No ({who}). {text}".strip()))
    if code == 0 and answer == "Yes":
        return Verdict(ALLOW, f"umwayi: Yes ({who}). {text}".strip())
    if code == 3 and answer == "Ask me first":
        return Verdict(ASK, _next("ask", f"umwayi: Ask me first ({who}). {text}".strip()))
    return Verdict(DENY, _next("blocked", f"umwayi: blocked, unexpected answer (exit {code})."))


# ------------------------------------------------------------- input


def read_hook_input(stream) -> dict:
    """Read one JSON object from a binary stream, with a size limit."""
    raw = stream.read(MAX_INPUT_BYTES + 1)
    if len(raw) > MAX_INPUT_BYTES:
        raise AdapterError("the hook input is larger than the adapter reads")
    if not raw.strip():
        raise AdapterError("the hook input is empty")
    try:
        data = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        raise AdapterError("the hook input is not valid JSON") from None
    if not isinstance(data, dict):
        raise AdapterError("the hook input is not a JSON object")
    return data


def find_umwayi_src(start: Path) -> Path | None:
    """The folder that holds the umwayi package, if the adapter sits inside an umwayi-os checkout."""
    for parent in [start, *start.parents]:
        if (parent / "umwayi" / "__init__.py").is_file():
            return parent
    return None


# --------------------------------------------- shared by Kiro and generic


PATH_ALIASES = ("filePath", "file_path", "filepath", "file")  # the other names a CLI gives the file of a write or an edit
_KEY = re.compile(r"^[A-Za-z][A-Za-z0-9_]{0,39}$")
_NAME = re.compile(r"^[a-z][a-z0-9-]{0,19}$")


def resolve_path(cwd, path):
    """G-0625: `path` made absolute against `cwd`, `..` and links followed (normalise, then realpath), or None when it cannot
    be done: no usable cwd, or a path that is empty, not printable or too long. The rule then sees the path unchanged.
    The prefix test itself stays in umwayi.rules (a whole folder with its trailing slash), so `<folder>-evil/` is outside."""
    import os
    folder = clean_cwd(cwd)
    if folder is None or not isinstance(path, str) or not path or "\x00" in path or not path.isprintable() or len(path) > MAX_CWD:
        return None
    return os.path.realpath(posixpath.join(folder, path))


def generic_action(platform: str, tool_name, tool_input, cwd=None) -> dict:
    """The action for a platform whose tool_input fields are not documented (Kiro) or not known (generic).

    Every top level string field of tool_input with a plain key is sent as input_<key>,
    for example tool_input {"command": "ls"} becomes "input_command": "ls". The prefix
    means a field can never replace type, platform or tool. Nothing is cut.
    """
    if not isinstance(tool_name, str) or not tool_name.strip() or len(tool_name) > 200:
        raise AdapterError("the hook input has no usable tool_name")
    if not isinstance(tool_input, dict):
        raise AdapterError("the hook input has no tool_input object")
    part = _TYPE_PART.sub("_", tool_name.lower()).strip("_")
    action = {"type": "tool_unknown" if not part else ("tool_long_name" if len(part) > MAX_TYPE_NAME else f"tool_{part}"),
              "platform": platform, "tool": tool_name}
    for key, value in tool_input.items():
        if isinstance(key, str) and _KEY.match(key) and isinstance(value, str):
            action[f"input_{key}"] = value
    # E37-09: OpenCode Code Mode (`execute`, JavaScript in `code`) is a shell call to the rules: the type is tool_shell and the code is the
    # `input_command`, so every No rule on a shell command (guard files, owner commands, push to main) applies to it. A call that no rule
    # names is still Ask me first (the owner's text in rules.yaml), now with one rule or the shell type to name in the block.
    if platform == "opencode" and part == "execute":
        action["type"] = "tool_shell"
        text = action.get("input_command", action.get("input_code"))
        if text is not None:
            action["input_command"] = text
    # G-0703a: the folder the call runs in, as `cwd` (the field the Muse and Claude Code actions carry), so a rule that holds a call to the task
    # worktrees (`cwd__prefix`) can match an OpenCode shell call too. The `workdir` of the call is joined to the hook's cwd and the links are
    # followed, so a link inside the folder cannot name a place outside it. A cwd that is not plain is left out and such a rule does not match.
    folder = clean_cwd(cwd)
    workdir = tool_input.get("workdir")
    if folder is not None and isinstance(workdir, str) and workdir.strip():
        folder = clean_cwd(posixpath.normpath(posixpath.join(folder, workdir))) if "\x00" not in workdir else None
    if folder is not None:
        import os
        action["cwd"] = clean_cwd(os.path.realpath(folder)) or folder
    # G-0624: one canonical path field. OpenCode 2.3.0 sends `path` (a relative one for a write, an absolute one for a later edit);
    # its permission ask has been seen with `filePath`. Both stay, so a rule on either name still matches; `path` is filled from
    # the first alias only when the call has no `path` of its own (an explicit `path` is never replaced).
    if "input_path" not in action:
        for alias in PATH_ALIASES:
            if f"input_{alias}" in action:
                action["input_path"] = action[f"input_{alias}"]
                break
    # G-0625: a path the CLI gave relative to its folder is made absolute against the `cwd` the hook gave (the original stays in
    # input_<key>_given). Without a usable cwd nothing changes, and a rule on the absolute folder asks, as before.
    for key in ("path",) + PATH_ALIASES:
        given = action.get(f"input_{key}")
        resolved = resolve_path(cwd, given) if cwd is not None and given is not None else None
        if resolved is not None and resolved != given:
            action[f"input_{key}_given"] = given
            action[f"input_{key}"] = resolved
    return action


# G-0704a: the path check for a shell call that starts with `rm`. The scoped Yes rule of G-0703a matches text and the call's cwd only, so a
# link made inside a task worktree by a tool other than `ln` (a written git checkout, an archive extract, a file write of a link) would let
# `rm link/x` delete outside it. This check runs in the adapters before any rule is asked: every argument is made absolute against the cwd
# with the links followed, and the call is refused when it leaves the real task worktree folder, names an owner file, or is in a guard folder.
WORKTREES_SUFFIX = "-worktrees"  # umwayi.goalgit.SUFFIX: the folder that holds the task worktrees is the real root path plus this
RM_GUARD_NAMES = ("rules.yaml", "queue.md", "agents.yaml", "units.yaml", "autonomy.yaml", "guidance.yaml", "credits.yaml", "jobs.yaml",
                  "main-goal.md", "projects.json", "logbook.md", ".git", ".umwayi", ".opencode", "opencode.json")  # umwayi.amend.OWNER_WORDS (a test pins them equal)
_GLOB = re.compile(r"[*?\[\]{}]")
RM_REASON = ("an rm argument crosses a symbolic link, resolves outside the task worktree, or names an owner file or a guard folder "
             "(.git, .umwayi, .opencode); give the real path with no link in it")
RM_GUARD_RULE = "rm-path-guard"  # Q-1448: the rule name of the logbook row that a refusal writes (umwayi.rules.log_guard_block)


def _under(path: str, folder: str) -> bool:
    return path.startswith(folder.rstrip("/") + "/")


def _crosses_link(base: str, arg: str, floor: str) -> bool:
    """Q-1453 (G-0401 ask 1, openat2 RESOLVE_NO_SYMLINKS): True when the folder of the call (below `floor`) or the walk of `arg` from `base`,
    step by step, meets a symbolic link (also a dangling one). No link is followed, so `..` is exact: it is only taken before any link was met."""
    import os
    cur = floor
    for part in [p for p in base[len(floor):].split("/") if p]:
        cur = cur.rstrip("/") + "/" + part
        if os.path.islink(cur):
            return True
    cur = base
    for part in arg.split("/"):
        if part in ("", "."):
            continue
        cur = posixpath.dirname(cur) if part == ".." else cur.rstrip("/") + "/" + part
        if part != ".." and os.path.islink(cur):
            return True
    return False


def rm_guard(action: dict, root) -> str | None:
    """G-0704a: why a shell call that starts with `rm` is refused, or None (not an rm call, or not run in a task worktree: the rules decide).
    `action` is the action of the call (`cwd`, and `command` or `input_command`); `root` is the umwayi root. Every refusal is a No."""
    import glob
    import os
    import shlex
    command = action.get("command") if isinstance(action.get("command"), str) else action.get("input_command")
    if not isinstance(command, str) or not re.match(r"\s*rm(\s|$)", command):
        return None
    cwd = action.get("cwd")
    if not isinstance(cwd, str) or not cwd.startswith("/"):
        return None
    wt = os.path.realpath(str(root)) + WORKTREES_SUFFIX
    real_cwd = os.path.realpath(cwd)
    if not (_under(real_cwd, wt) or _under(posixpath.normpath(cwd), wt) or real_cwd == wt):
        return None  # not a task worktree call: the other rules decide
    if not _under(real_cwd, wt):
        return RM_REASON  # the folder is named inside the worktrees but a link leads out of them
    task = wt + "/" + real_cwd[len(wt) + 1:].split("/", 1)[0]
    base = posixpath.normpath(cwd)
    if not _under(base, wt):
        return RM_REASON
    try:
        words = shlex.split(command)
    except ValueError:
        return RM_REASON
    args, options = [], True
    for w in words[1:]:
        if options and w == "--":
            options = False
        elif options and w.startswith("-") and len(w) > 1:
            continue
        else:
            args.append(w)
    for arg in args:
        if not arg or "\x00" in arg or arg.startswith("~") or "$" in arg or "`" in arg:
            return RM_REASON
        found = [arg]
        if _GLOB.search(arg):
            head = re.split(r"[*?\[\]{}\\]", arg, maxsplit=1)[0]
            found = [head.rsplit("/", 1)[0] if "/" in head else "."]
            found += [os.path.relpath(m, real_cwd) for m in glob.glob(os.path.join(real_cwd, arg))]
        for one in found:
            if _crosses_link(base, one, wt):  # Q-1453: any link on the way is refused, inside the worktree or out of it
                return RM_REASON
            path = os.path.realpath(os.path.join(real_cwd, one))
            if not _under(path, task):
                return RM_REASON
            if any(part.lower() in RM_GUARD_NAMES for part in path[len(task) + 1:].split("/")):
                return RM_REASON
    return None


def log_guard_refusal(action: dict, root, umwayi_src=None, timeout: float = 5.0) -> bool:
    """Q-1448: write the refusal of rm_guard as the logbook row of a No (rule `rm-path-guard`, command word `rm`, matched word `rm`, never the
    call text) through `umwayi.rules.log_guard_block`, so `Blocked:` counts, `goalrun.block_hit_since` and the 5 minute swap see it. Runs the
    umwayi package in a child like `run_check` does (this module imports nothing of umwayi). True when the row was written; never raises."""
    code = ("import json,sys;from pathlib import Path;from umwayi import rules;"
            "rules.log_guard_block(Path(sys.argv[1]), sys.argv[2], json.loads(sys.stdin.read()))")
    try:
        proc = subprocess.run([sys.executable, "-c", code, str(root), RM_GUARD_RULE], input=json.dumps(action).encode("utf-8"),
                              capture_output=True, timeout=timeout, env=_child_env(umwayi_src), cwd=str(root), shell=False, check=False)
    except (subprocess.TimeoutExpired, OSError):
        return False
    return proc.returncode == 0


MUSE_FOLDER = ".muse"  # the folder of the hook file that umwayi writes for a Muse run that writes


def muse_action(data: dict) -> dict:
    """The action of a Muse Code tool call (the hook input seen on Muse Code 1.4.28, 2026-12-12: `tool_name`, `tool_input`
    and `cwd`; a write has `path` and `content`, a shell command has `command` and `workdir`).

    The generic fields (`input_<key>`) plus the three a rule of a goal worktree needs, under the names the Claude Code
    builder rules use: `cwd` (the folder of the call: the `workdir` of a shell command when it has one, else the hook's
    `cwd`), `path` (the `path` of the input made absolute against `cwd`, links followed, so `..` or a link cannot leave
    the folder unseen) and `command`. A field that is not a plain value is left out, so a rule that needs it does not match."""
    import os
    action = generic_action("muse", data.get("tool_name"), data.get("tool_input"))
    tool_input = data["tool_input"]
    cwd = clean_cwd(data.get("cwd"))
    if cwd is not None:
        folder, workdir = cwd, tool_input.get("workdir")
        if "workdir" in tool_input:
            folder = (clean_cwd(posixpath.normpath(posixpath.join(cwd, workdir)))
                      if isinstance(workdir, str) and workdir and "\x00" not in workdir else None)
        if folder is not None:
            action["cwd"] = folder
        path = tool_input.get("path")
        if isinstance(path, str) and path and "\x00" not in path and path.isprintable() and len(path) <= MAX_CWD:
            action["path"] = os.path.realpath(posixpath.join(cwd, path))
    command = tool_input.get("command")
    if isinstance(command, str):
        action["command"] = command
    return action


def muse_guard(action: dict) -> str | None:
    """Why a Muse tool call is refused before any rule is asked, or None. The hook file is what makes Muse ask the gate, so
    no call may name its folder: not a path in it, and not a shell command or any other text field that holds its name."""
    cwd, path = action.get("cwd"), action.get("path")
    for key, value in action.items():
        if key != "platform" and isinstance(value, str) and MUSE_FOLDER in value:
            return "the call names the .muse folder, which holds the hook file of this run"
    if isinstance(path, str) and isinstance(cwd, str):
        import os
        hook_folder = os.path.realpath(posixpath.join(cwd, MUSE_FOLDER))
        if path == hook_folder or path.startswith(hook_folder + "/"):
            return "the call names the .muse folder, which holds the hook file of this run"
    return None


def touch_mark(path) -> None:
    """Add one byte to the mark file of a run: the proof, read by umwayi after the run, that the helper asked the gate.
    The file must exist already (umwayi made it, in a private folder); anything else is an AdapterError, so the call is denied."""
    import os
    if not isinstance(path, str) or not path.startswith("/"):
        raise AdapterError("--mark must be an absolute path")
    try:
        fd = os.open(path, os.O_WRONLY | os.O_APPEND | getattr(os, "O_NOFOLLOW", 0))
        try:
            os.write(fd, b"1")
        finally:
            os.close(fd)
    except OSError:
        raise AdapterError("the mark file of this run could not be written") from None


def check_platform_name(name: str) -> str:
    if not isinstance(name, str) or not _NAME.match(name):
        raise AdapterError("--platform must be lowercase letters, digits and '-' (up to 20)")
    return name


def add_queue_item(root: Path, title: str, recommendation: str, umwayi_src: Path | None = None,
                   timeout: float = 5.0, python: str | None = None) -> tuple[bool, str]:
    """Ask me first on a platform with no ask: one open decision for the owner, never two.

    Runs `umwayi queue add --kind decision --if-not-open`. Returns (ok, the line umwayi printed or why not).
    """
    try:
        proc = subprocess.run(
            umwayi_command(root, python) + ["queue", "add", "--kind", "decision", title,
                                            "--recommendation", recommendation, "--if-not-open"],
            capture_output=True, timeout=timeout, env=_child_env(umwayi_src), cwd=str(root),
            shell=False, check=False, stdin=subprocess.DEVNULL,
        )
    except subprocess.TimeoutExpired:
        return False, "the queue item could not be added in time"
    except OSError:
        return False, "the queue item could not be added (umwayi could not be started)"
    line = proc.stdout.decode("utf-8", "replace").strip().splitlines()[:1]
    if proc.returncode != 0 or not line:
        return False, f"the queue item could not be added (exit {proc.returncode})"
    return True, line[0][:200]


def ask_title(platform_label: str, action: dict) -> str:
    return f"{platform_label} asks first: may it do {action['type']}?"


def ask_recommendation(platform_label: str, verdict: Verdict, action: dict) -> str:
    text = (f"{platform_label} has no ask answer, so umwayi denied this call ({verdict.reason}). "
            f"To allow calls like it, add a Yes rule for type {action['type']} in rules.yaml. "
            "Answering this item does not allow the call.")
    return text.replace("|", "/")[:500]


def parse_args(argv: list, extra_flags: tuple = (), extra_switches: tuple = ()) -> dict:
    """--root DIR (required), --umwayi-src DIR, --timeout SECONDS, plus the adapter's own flags.

    Raises AdapterError for anything unknown or incomplete: the adapter blocks.
    """
    args, out = list(argv), {"timeout": DEFAULT_TIMEOUT}
    flags = ("--root", "--umwayi-src", "--timeout") + tuple(extra_flags)
    while args:
        flag = args.pop(0)
        if flag in extra_switches:
            out[flag] = True
            continue
        if flag not in flags or not args:
            raise AdapterError(f"unknown or incomplete argument {flag[:40]!r}")
        value = args.pop(0)
        if flag == "--timeout":
            try:
                out["timeout"] = float(value)
            except ValueError:
                raise AdapterError("--timeout must be a number of seconds") from None
            if not 0 < out["timeout"] <= 600:
                raise AdapterError("--timeout must be from 0 to 600 seconds")
        else:
            out[flag] = value
    if "--root" not in out:
        raise AdapterError("--root is required (the umwayi folder with rules.yaml)")
    root = Path(out["--root"])
    if not root.is_dir():
        raise AdapterError("the --root folder does not exist")
    out["root"] = root.resolve()
    out["umwayi_src"] = Path(out["--umwayi-src"]) if "--umwayi-src" in out else None
    return out
