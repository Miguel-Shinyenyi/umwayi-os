"""M2, the first part: the Muse route as pure functions, tested with a fake only. Nothing here starts a process.

`muse exec` is Meta's Muse Code in headless mode. This module builds its command line, scrubs the child environment, writes the text of
`.muse/hooks.json` and checks the facts a run needs. It refuses with the fixed words of docs/muse-route-design.md. It never starts
`muse`: the start goes through the process path of umwayi/agents.py in a later part (an owner stop of its own, with a fake `muse` script).

What it enforces and what it does not: it builds a command that always carries `--max-model-steps` and `--contributor-mode off` and that never
carries `--yolo` or `--disable-sandbox`. It does not confirm Muse's own sandbox (no read-only command says whether it is on: the design note,
M3), so it refuses `--disable-approval`. The label until W40 shows a real enforced run: cooperative, plus Muse's own sandbox. The format of
`.muse/hooks.json` below is assumed to be the one of Claude Code hooks and is NOT confirmed against a real Muse until M3.

Content sent to Muse on free credits may be used by Meta for product improvement (owner's acceptance, D-93): public umwayi-os work only.
"""
from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

from umwayi import credits, fsutil, units

MUSE_MISSING = "muse_missing"
HOOK_FILE_MISSING = "hook_file_missing"
KEY_VARIABLE_FOUND = "key_variable_found"
PRIVATE_REPO_NAMED = "private_repo_named"
YOLO_REFUSED = "yolo_refused"
SANDBOX_UNCONFIRMED = "sandbox_unconfirmed"  # new word: --disable-approval is refused until M3 can confirm the sandbox
STEP_CAP_MISSING = "step_cap_missing"  # new word: a run without a step cap is not built
HOOK_FILE_PRESENT = "hook_file_present"  # a writing run: the run folder already has a .muse/hooks.json that umwayi did not write
HOOK_NOT_CONFIRMED = "hook_not_confirmed"  # a writing run ended and the gate was never asked
HOOK_FILE_CHANGED = "hook_file_changed"  # a writing run ended and the hook file is not the one umwayi wrote

NEXT_STEP = {
    MUSE_MISSING: "Install Muse Code and put `muse` on the PATH, then try again.",
    HOOK_FILE_MISSING: "Write .muse/hooks.json in the run folder with `muse_hooks_text`, then try again.",
    KEY_VARIABLE_FOUND: "umwayi removes the variable from the child; nothing to do, the name is logged.",
    PRIVATE_REPO_NAMED: "Only a root the owner marked public may go to Muse. Do not send this work to Muse.",
    YOLO_REFUSED: "umwayi never removes Muse's sandbox or approvals. Remove the flag.",
    SANDBOX_UNCONFIRMED: "No read-only command confirms Muse's sandbox yet (M3). Run with Muse's default approvals.",
    STEP_CAP_MISSING: "Give the goal a step cap, a whole number from 1 to 1000.",
    HOOK_FILE_PRESENT: "Remove .muse/hooks.json from the run folder: umwayi writes its own for a Muse run that writes.",
    HOOK_NOT_CONFIRMED: "Muse did not ask umwayi's gate in this run. Do not use what it wrote; look at the run folder by hand.",
    HOOK_FILE_CHANGED: "The hook file was changed during the run. Do not use what it wrote; look at the run folder by hand.",
}
FORBIDDEN_FLAGS = ("--yolo", "--disable-sandbox")
# G-0256 (owner, 2026-12-12): every Muse run that umwayi starts is read only. Muse does not load a project hook in a folder
# it does not trust, so umwayi's gate cannot see its tool calls (docs/muse-trust-and-hook.md). With these flags Muse has no
# tool that needs the gate: it cannot write a file, run a command or reach the web. Shown to hold on Muse Code 1.4.28
# (2026-12-12, a scratch folder: a write and a shell command were both skipped, a read worked). So a Muse agent can be a
# judge, a tester or a guide with these flags.
READ_ONLY_FLAGS = ("--disable-shell", "--disable-write", "--disable-web-tools")
# The owner, 2026-12-12 ("change the muse rule so it builds too"): a Muse run that writes. `--trust-workspace` makes Muse
# load the run folder's `.muse/hooks.json`, so umwayi's gate is asked before each tool call. Shown on Muse Code 1.4.28 in a
# scratch folder (three runs, 2026-12-12): the PreToolUse command ran before `read_file`, `write_file` and `bash`; its input
# is one JSON object with `tool_name`, `tool_input` and `cwd`; an exit 2 stopped a write and a shell command. The web stays
# off. A caller asks for these flags with `write=True`: agents.py does for an agent with `writes: true`, after it wrote the
# hook file (`write_hook_file`), and it checks after the run that the gate was asked (docs/muse-trust-and-hook.md).
WRITE_FLAGS = ("--trust-workspace", "--disable-web-tools")
APPROVAL_FLAG = "--disable-approval"
MAX_STEPS = 1000
MODEL_MESSAGE = "model must be 1 to 80 letters, digits, '.', '-' or '_' and must not start with '-'"
_MODEL_RE = re.compile(r"[A-Za-z0-9._][A-Za-z0-9._-]{0,79}")
# Try 7, Opt-4: the words of `--reasoning-effort` in `muse exec --help`
# (none|minimal|low|medium|high|xhigh|max|ultra; `--effort` is its alias).
EFFORTS = ("none", "minimal", "low", "medium", "high", "xhigh", "max", "ultra")
EFFORT_MESSAGE = "effort must be one of none, minimal, low, medium, high, xhigh, max or ultra"
# Try 7, Opt-3: the words of `--context-compaction-strategy` in `muse exec --help`.
# `auto` leaves the choice to the helper, `off` asks for no strategy flag (the
# installed binary lists no flag that switches compaction off).
COMPACTION_STRATEGIES = ("summary-preserved-suffix/v1", "prefix-extension-summary/v1",
                         "prefix-extension-inventory-summary/v1")
COMPACTION_AUTO = "auto"
COMPACTION_OFF = "off"
COMPACTION_MESSAGE = ("compaction must be auto, off or one of summary-preserved-suffix/v1, "
                      "prefix-extension-summary/v1, prefix-extension-inventory-summary/v1")
# Try 7, Opt-3: the agent file range for `--max-tool-output-bytes` (the binary allows 0 or >= 9).
MIN_TOOL_OUTPUT_BYTES = 1024
MAX_TOOL_OUTPUT_BYTES = 10485760
TOOL_OUTPUT_MESSAGE = "max_tool_output_bytes must be a whole number from 1024 to 10485760"
_GONE_RE = re.compile(r"\bmodel\s+['\"]?([A-Za-z0-9._][A-Za-z0-9._-]{0,79})['\"]?\s+does not exist or you lack access",
                       re.IGNORECASE)
MODEL_GONE = "model_gone"
KEY_WORDS = ("KEY", "TOKEN", "SECRET", "PASSWORD", "CREDENTIAL")
_SAFE_ARG = re.compile(r"^[A-Za-z0-9._/@:=+,-][A-Za-z0-9._/@:=+, -]{0,300}$")
HOOK_BYTES = 64 * 1024


class MuseRefused(Exception):
    """A refusal with a fixed reason word and the next step. `str(e)` is `reason: next step`."""

    def __init__(self, reason: str):
        self.reason = reason
        super().__init__(f"{reason}: {NEXT_STEP[reason]}")


def command(max_steps, prompt_file: str, extra=(), write: bool = False) -> list:
    """The `muse exec` argument list. Always `--max-model-steps N` and `--contributor-mode off`; `--json` so a reader can parse the run.

    `extra` is a list of further arguments. `--yolo` and `--disable-sandbox` are refused (YOLO_REFUSED), also when written as
    `--flag=value`; `--disable-approval` is refused until the sandbox can be confirmed (SANDBOX_UNCONFIRMED). Any other argument must be a
    plain word without a shell character; an odd one is a ValueError, never passed on."""
    if isinstance(max_steps, bool) or not isinstance(max_steps, int) or not 1 <= max_steps <= MAX_STEPS:
        raise MuseRefused(STEP_CAP_MISSING)
    if not isinstance(prompt_file, str) or not _SAFE_ARG.match(prompt_file):
        raise ValueError("the prompt file is a plain path")
    for arg in extra:
        word = str(arg).split("=", 1)[0].lower()
        if word in FORBIDDEN_FLAGS:
            raise MuseRefused(YOLO_REFUSED)
        if word == APPROVAL_FLAG:
            raise MuseRefused(SANDBOX_UNCONFIRMED)
    for arg in extra:
        if not isinstance(arg, str) or not _SAFE_ARG.match(arg):
            raise ValueError("an extra argument is a plain word")
        if arg.lower().split("=", 1)[0] in ("--max-model-steps", "--contributor-mode", "--trust-workspace", "--enable-shell-tool"):
            raise ValueError("the step cap, the contributor flag and what Muse may do are set by umwayi, not by the caller")
    if write is not True and write is not False:
        raise ValueError("write is True or False")
    return ["muse", "exec", "--max-model-steps", str(max_steps), "--contributor-mode", "off", "--json",
            *(WRITE_FLAGS if write else READ_ONLY_FLAGS), "--prompt-file", prompt_file, *extra]


def check_model(model) -> str:
    """A Muse model word from agents.yaml: one token of 1 to 80 letters, digits, dot, dash or underscore, never
    starting with a dash and with no slash. Anything else is a ValueError with the fixed field message, never the value."""
    if not isinstance(model, str) or _MODEL_RE.fullmatch(model) is None:
        raise ValueError(MODEL_MESSAGE)
    return model


def check_effort(effort) -> str:
    """A Muse reasoning effort word from agents.yaml or `agent run --effort`: one of EFFORTS. Anything else is a
    ValueError with the fixed field message, never the value."""
    if not isinstance(effort, str) or effort not in EFFORTS:
        raise ValueError(EFFORT_MESSAGE)
    return effort


def check_compaction(value) -> str:
    """A Muse compaction word from agents.yaml: `auto`, `off` or one of COMPACTION_STRATEGIES. Anything else is a
    ValueError with the fixed field message, never the value."""
    if not isinstance(value, str) or value not in (COMPACTION_AUTO, COMPACTION_OFF, *COMPACTION_STRATEGIES):
        raise ValueError(COMPACTION_MESSAGE)
    return value


def check_tool_output_bytes(value) -> int:
    """A `max_tool_output_bytes` value from agents.yaml: a whole number from MIN_TOOL_OUTPUT_BYTES to
    MAX_TOOL_OUTPUT_BYTES. Anything else is a ValueError with the fixed field message, never the value."""
    if isinstance(value, bool) or not isinstance(value, int) \
            or not MIN_TOOL_OUTPUT_BYTES <= value <= MAX_TOOL_OUTPUT_BYTES:
        raise ValueError(TOOL_OUTPUT_MESSAGE)
    return value


def model_gone_name(output) -> str | None:
    """The model name in a `does not exist or you lack access` failure, or None. Only a strict read counts: the word
    `model`, then one valid model word in optional quotes, then the fixed phrase. Anything else, and any non-text, is None."""
    if not isinstance(output, str) or not output:
        return None
    m = _GONE_RE.search(output)
    return m.group(1) if m else None


def model_gone_line(name: str) -> str:
    """The fixed line reported when a Muse start fails because its model is gone. The name is the file model, else the
    name Muse gave, else `default`; it is never read from anywhere else."""
    return (f"refused: {MODEL_GONE}. The model {name} is not available to this account. "
            "Nothing was spent beyond the failed start. Pick another in agents.yaml or in Muse.")


def exec_argv(max_steps, prompt: str, command_path: str = "muse", write: bool = False,
              model: str | None = None, effort: str | None = None, compaction: str | None = None,
              max_tool_output_bytes: int | None = None, session_id: str | None = None,
              no_session_log: bool = False, extra=()) -> list:
    """The `muse exec` argument list of a run, with the prompt as the LAST argument (design note, Q-m1: as for Claude Code; a file would need a temporary
    folder). The same flags as `command`: always `--max-model-steps N` and `--contributor-mode off`, `--json`, never `--yolo` or `--disable-sandbox` or
    `--disable-approval`. `command_path` replaces the word `muse` (the caller gives the absolute path it found). A prompt that is empty, holds a NUL or
    starts with `-` is a ValueError: it could be read as a flag. Every option None or False (the default) builds byte for byte the list of before: a model
    word is checked with `check_model` and passed as `--model MODEL`, an effort word with `check_effort` as `--reasoning-effort`, a strategy word with
    `check_compaction` as `--context-compaction-strategy` (`auto` and `off` carry no flag: the installed binary lists none for them), a byte count with
    `check_tool_output_bytes` as `--max-tool-output-bytes N`, a session id as `--session-id ID` and a true `no_session_log` as `--no-session-log`,
    each before the prompt, which stays last. `extra` holds further flags (Opt-1 `--output-schema`, Opt-7 `--image`,
    Opt-8 `--permission-profile`) before the prompt; empty by default, validated the way `command` validates extras."""
    if not isinstance(prompt, str) or not prompt.strip() or "\x00" in prompt or prompt.lstrip().startswith("-") or len(prompt) > 100_000:
        raise ValueError("the prompt must be text that does not start with '-', has no NUL and is at most 100000 characters")
    if model is not None:
        check_model(model)
    if effort is not None:
        check_effort(effort)
    if compaction is not None:
        check_compaction(compaction)
    if max_tool_output_bytes is not None:
        check_tool_output_bytes(max_tool_output_bytes)
    if session_id is not None:
        if not isinstance(session_id, str) or not _SAFE_ARG.match(session_id):
            raise ValueError("the session id is a plain word")
    if no_session_log is not True and no_session_log is not False:
        raise ValueError("no_session_log is True or False")
    given = list(extra)  # command() reads its extras twice, so a list, never an iterator
    full = command(max_steps, "prompt.txt", extra=given, write=write)
    argv = full[:len(full) - 2 - len(given)] + given  # drop `--prompt-file prompt.txt`: the flags, validated once, in one place
    tail = []
    if model is not None:
        tail += ["--model", model]
    if effort is not None:
        tail += ["--reasoning-effort", effort]
    if compaction is not None and compaction not in (COMPACTION_AUTO, COMPACTION_OFF):
        tail += ["--context-compaction-strategy", compaction]
    if max_tool_output_bytes is not None:
        tail += ["--max-tool-output-bytes", str(max_tool_output_bytes)]
    if session_id is not None:
        tail += ["--session-id", session_id]
    if no_session_log is True:
        tail += ["--no-session-log"]
    return [command_path, *argv[1:], *tail, prompt]


_SESSION_UUID = __import__("re").compile(r"[0-9a-fA-F]{8}-(?:[0-9a-fA-F]{4}-){3}[0-9a-fA-F]{12}")


def session_id(output) -> str | None:
    """G-0398 (Q-1160, owner 2026-12-21: the CLI makes the id, umwayi only grabs it): the id of the session a `muse exec --json` run
    made, out of its event stream: the `stream` of an event whose `kind` is `session` holds it as `id` (seen on Muse Code 1.5.1, the
    Mac test of 2026-12-21). Only a whole UUID is kept. None when no event names a session. Never raises."""
    if not isinstance(output, str):
        return None
    for line in output.split("\n"):
        if not line.startswith("{"):
            continue
        try:
            d = json.loads(line)
        except ValueError:
            continue
        stream = d.get("stream") if isinstance(d, dict) else None
        if isinstance(stream, dict) and stream.get("kind") == "session" and isinstance(stream.get("id"), str) \
                and _SESSION_UUID.fullmatch(stream["id"]):
            return stream["id"]
    return None


def final_text(output) -> str | None:
    """The answer of a `muse exec --json` run, out of its event stream. Muse prints one JSON object per line and its
    answer is the `text` of the last `run.terminal.completed` event whose `terminal` is `completed` (seen on Muse Code
    1.4.28, 2026-12-12). None when the output holds no Muse event at all (it is not such a stream, so the caller reads it
    as it is). An empty text when there are events and no completed end: a run that did not end well has no answer.
    The prompt is echoed in other events and is never taken. Total: any text gives an answer, never an exception."""
    if not isinstance(output, str):
        return None
    events, text = 0, ""
    for line in output.split("\n"):
        if not line.startswith("{"):
            continue
        try:
            d = json.loads(line)
        except ValueError:
            continue
        if not isinstance(d, dict) or not isinstance(d.get("payload_type"), str):
            continue
        events += 1
        p = d.get("payload")
        if d["payload_type"] == "run.terminal.completed" and isinstance(p, dict) and p.get("terminal") == "completed" \
                and isinstance(p.get("text"), str):
            text = p["text"]
    return text if events else None


def is_key_variable(name: str) -> bool:
    """A MUSE or META variable whose name says it holds a key, a token or a secret."""
    up = name.upper()
    return up.startswith(("MUSE", "META")) and any(w in up for w in KEY_WORDS)


def child_env(environ) -> tuple:
    """(env, removed): a copy of `environ` without the Muse and Meta key variables, and the sorted NAMES removed (never a value)."""
    removed = sorted(k for k in environ if is_key_variable(k))
    return {k: v for k, v in environ.items() if k not in removed}, removed


def muse_hooks_text(gate_command: str) -> str:
    """The text of `.muse/hooks.json`: one PreToolUse hook that runs `gate_command`, the umwayi gate, which answers Yes, No or Ask me first.

    The format is assumed to match Claude Code's and is unconfirmed against a real Muse (M3). The gate fails closed: a missing or
    failing command must be treated by the hook as a No."""
    if not isinstance(gate_command, str) or not gate_command.strip() or "\n" in gate_command:
        raise ValueError("the gate command is one line")
    doc = {"hooks": {"PreToolUse": [{"matcher": "*", "hooks": [{"type": "command", "command": gate_command}]}]}}
    return json.dumps(doc, indent=2) + "\n"


def check_hook_file(run_folder, gate_command: str) -> None:
    """Refuse with HOOK_FILE_MISSING unless `.muse/hooks.json` of the run folder exists, is JSON and has a PreToolUse command that is
    exactly `gate_command`. Reads one small file; writes nothing."""
    path = Path(run_folder) / ".muse" / "hooks.json"
    try:
        doc = json.loads(fsutil.read_regular(path, HOOK_BYTES).decode("utf-8"))
        entries = doc["hooks"]["PreToolUse"]
        ok = any(h.get("command") == gate_command for e in entries for h in e["hooks"])
    except (OSError, fsutil.TooBig, ValueError, KeyError, TypeError, AttributeError):
        ok = False
    if not ok:
        raise MuseRefused(HOOK_FILE_MISSING)


def exclude_file(run_folder) -> Path | None:
    """The `info/exclude` of the git repository that `run_folder` is the top of, or None when it is not one. A worktree's
    `.git` is a file that names its git folder, and that folder's `commondir` names the shared one. Reads two small files."""
    git = Path(run_folder) / ".git"
    try:
        if git.is_dir():
            return git / "info" / "exclude"
        first = fsutil.read_regular(git, HOOK_BYTES).decode("utf-8").splitlines()[0]
        if not first.startswith("gitdir: "):
            return None
        folder = (Path(run_folder) / first[len("gitdir: "):].strip()).resolve()
        common = folder / "commondir"
        if common.is_file():
            folder = (folder / fsutil.read_regular(common, HOOK_BYTES).decode("utf-8").strip()).resolve()
        return folder / "info" / "exclude"
    except (OSError, fsutil.TooBig, ValueError, IndexError):
        return None


EXCLUDE_LINE = "/.muse/"


def make_mark(path) -> bool:
    """Make the new, empty mark file of a writing run (the gate touches it when it is asked). False when it is already
    there or cannot be made: the run then does not start. Never raises."""
    try:
        with open(path, "xb"):
            pass
        return True
    except OSError:
        return False


def write_hook_file(run_folder, gate_command: str) -> str:
    """Write `.muse/hooks.json` for a Muse run that writes, and return its text. Refuses with HOOK_FILE_PRESENT when the
    file, or a link in its place, is already there: umwayi never replaces a hook file it did not write. When the run folder
    is a git repository, `/.muse/` is added to its `info/exclude` first, so the file can never be part of a commit; when
    that line cannot be written the run is refused the same way."""
    text = muse_hooks_text(gate_command)
    folder = Path(run_folder) / ".muse"
    path = folder / "hooks.json"
    if folder.is_symlink() or path.is_symlink() or path.exists():
        raise MuseRefused(HOOK_FILE_PRESENT)
    try:
        exclude = exclude_file(run_folder)
        if exclude is not None:
            have = exclude.read_text(encoding="utf-8") if exclude.exists() else ""
            if EXCLUDE_LINE not in have.splitlines():
                exclude.parent.mkdir(parents=True, exist_ok=True)
                with open(exclude, "a", encoding="utf-8") as f:
                    f.write(("" if not have or have.endswith("\n") else "\n") + EXCLUDE_LINE + "\n")
        folder.mkdir(exist_ok=True)
        with open(path, "x", encoding="utf-8") as f:
            f.write(text)
    except OSError:
        raise MuseRefused(HOOK_FILE_PRESENT) from None
    return text


def remove_hook_file(run_folder, text: str) -> bool:
    """Take the hook file away after the run. True when it still held exactly `text` (what umwayi wrote). The `.muse`
    folder goes too when nothing is left in it. Never raises."""
    folder = Path(run_folder) / ".muse"
    path = folder / "hooks.json"
    try:
        same = not path.is_symlink() and fsutil.read_regular(path, HOOK_BYTES).decode("utf-8") == text
    except (OSError, fsutil.TooBig, ValueError):
        same = False
    try:
        path.unlink()
    except OSError:
        pass
    try:
        folder.rmdir()
    except OSError:
        pass
    return same


def gate_was_asked(mark_file) -> bool:
    """True when the mark file of the run holds at least one byte: the hook adds one at every call (`--mark`)."""
    try:
        return Path(mark_file).stat().st_size > 0
    except OSError:
        return False


def check_public(public_mark) -> None:
    """Refuse with PRIVATE_REPO_NAMED unless the owner's mark is exactly True. The route never infers it: a missing mark, "true" as text
    and 1 are all a refusal. The owner writes the mark by hand as a key `public: true` on the `muse` provider in units.yaml (the guide, G-0046); the caller reads it and no code writes it."""
    if public_mark is not True:
        raise MuseRefused(PRIVATE_REPO_NAMED)


def check_on_path(which) -> None:
    """Refuse with MUSE_MISSING when `which("muse")` finds nothing. `which` is `shutil.which` or a fake."""
    if not which("muse"):
        raise MuseRefused(MUSE_MISSING)


PROVIDER = "muse"  # the provider of units.yaml that a Muse agent draws on
GATE_NEXT_STEP = {
    "provider_unknown": "Write a `muse` provider in units.yaml (docs/budget-governor.md); only the owner decides the numbers.",
    "no_acceptance": "Only the owner writes the acceptance of the free credits in units.yaml; nothing is sent to Muse until then.",
    "paid_asks_every_goal": "A paid provider asks on every goal; the owner says Yes for this one.",
    "use_unknown": "There is no credit reading, or it is dated in the future: read the billing page (with the owner's yes) and write credits.yaml, then try again.",
    "no_credits": "Muse answered today that no usage credits are left. Add credits, then write a new reading in credits.yaml; a new day also tries again.",
    "credits_low": "The free credits are at or under the stop line (5 percent of the amount at acceptance by default): the owner decides.",
}


NO_CREDITS = "no_credits"
NO_CREDITS_FILE = ".umwayi/muse-no-credits"  # holds the day on which a Muse run answered that no usage credits are left
_NO_CREDIT_WORDS = ("no usage credits", "out of credits", "insufficient credit", "credits exhausted", "credit balance",
                    "no credits", "usage limit", "quota exceeded", "payment required")


def no_credits(output) -> bool:
    """True when the event stream of a Muse run that did not end well says that the usage credits are used up. Only an
    event that is not a completed end is read, and only for a few fixed phrases; the prompt's own text is never read
    (it is in `run.started` events, which are skipped). The exact words of Muse Code for this are not yet seen for real."""
    if not isinstance(output, str) or final_text(output):
        return False
    for line in output.split("\n"):
        if not line.startswith("{"):
            continue
        try:
            d = json.loads(line)
        except ValueError:
            continue
        kind = d.get("payload_type") if isinstance(d, dict) else None
        if not isinstance(kind, str) or not ("error" in kind or "failed" in kind or kind == "run.terminal.completed"):
            continue
        try:
            text = json.dumps(d.get("payload"))[:8000].lower()
        except (TypeError, ValueError):
            continue
        if any(word in text for word in _NO_CREDIT_WORDS):
            return True
    return False


NO_CREDITS_WORDS_FILE = ".umwayi/muse-no-credits-words"  # holds the words of the first Muse answer that named the credits
NO_CREDITS_WORDS_MAX = 600  # characters of the event that are kept
_WORDS_BEFORE = 200  # of these, at most this many stand before the first fixed phrase


def _strings(value):
    """Every text value inside a decoded JSON value."""
    if isinstance(value, str):
        yield value
    elif isinstance(value, (dict, list)):
        for inner in value.values() if isinstance(value, dict) else value:
            yield from _strings(inner)


def no_credits_words(output) -> str | None:
    """The words of the first event that makes `no_credits` true, as JSON text of its payload, at most NO_CREDITS_WORDS_MAX
    characters around the first fixed phrase. None when `no_credits` is false. An event of a run's start or input is never
    taken, and a text of 8 characters or more from such an event is removed from the words first, so a failure that
    echoes the prompt does not keep it. When the phrase stood only in such an echo, the event gives no words."""
    if not no_credits(output):
        return None
    events = []
    for line in output.split("\n"):
        if not line.startswith("{"):
            continue
        try:
            d = json.loads(line)
        except ValueError:
            continue
        if isinstance(d, dict) and isinstance(d.get("payload_type"), str):
            events.append(d)

    def given(kind: str) -> bool:
        return "started" in kind or "input" in kind

    echoed = set()
    for d in events:
        if given(d["payload_type"]):
            echoed.update(json.dumps(s)[1:-1] for s in _strings(d.get("payload")) if len(s) >= 8)
    for d in events:
        kind = d["payload_type"]
        if given(kind) or not ("error" in kind or "failed" in kind or kind == "run.terminal.completed"):
            continue
        text = json.dumps(d.get("payload"))
        for said in sorted(echoed, key=len, reverse=True):  # the longest first, so a part never hides the whole
            text = text.replace(said, "(removed)")
        low = text.lower()
        found = [at for at in (low.find(word) for word in _NO_CREDIT_WORDS) if at >= 0]
        if found:
            start = max(0, min(found) - _WORDS_BEFORE)
            return text[start:start + NO_CREDITS_WORDS_MAX]
    return None


def keep_no_credits_words(root, output) -> bool:
    """Keep the words of `no_credits_words` in NO_CREDITS_WORDS_FILE, so that a real message can be pinned in a test. Only
    the first capture is kept: a file, or a link, that is already there is never replaced. False when nothing was
    written: no words, no state folder, a state folder that is a link, or the file could not be made. Never raises."""
    try:
        words = no_credits_words(output)
        path = Path(root) / NO_CREDITS_WORDS_FILE
        if words is None or path.parent.is_symlink() or not path.parent.is_dir():
            return False
        with open(path, "x", encoding="utf-8") as f:
            f.write(words + "\n")
        return True
    except (OSError, ValueError, RecursionError):
        return False


def mark_no_credits(root, today: str) -> bool:
    """Write down that Muse had no usage credits today. False when it could not be written."""
    try:
        path = Path(root) / NO_CREDITS_FILE
        if path.is_symlink() or path.parent.is_symlink() or not path.parent.is_dir():
            return False
        path.write_text(str(today)[:10] + "\n", encoding="utf-8")
        return True
    except OSError:
        return False


def no_credits_day(root) -> str | None:
    """The day written by `mark_no_credits`, or None."""
    try:
        path = Path(root) / NO_CREDITS_FILE
        if path.is_symlink() or not path.is_file() or path.stat().st_size > 64:
            return None
        day = path.read_text(encoding="utf-8").strip()
        return day if re.fullmatch(r"\d{4}-\d{2}-\d{2}", day) else None
    except OSError:
        return None


def gates(u, readings: dict, today: str, none_day: str | None = None):
    """None when a Muse run may go on, else `(exit code, reason, text)`: the three gates before a run (M2 part 2, step 3), in order.

    1. the owner's `public: true` mark (`private_repo_named`, exit 2: the free credits may be used by the provider, so a free route takes public work only);
    2. the acceptance of the provider (`units.provider_gate`: `provider_unknown`, `no_acceptance`, `paid_asks_every_goal`, exit 3 Ask me first);
    3. the stop line (`units.stop_gate`: `credits_low` exit 2, `use_unknown` exit 3), with the reading of `credits.yaml`. The owner, 2026-12-12: the age
       of a reading stops nothing (a weekly notice says when a new one is due); only a missing reading or one dated in the future counts as unknown;
    4. `no_credits` (exit 2) when a Muse run answered today (`none_day`) that no usage credits are left and no reading was written since.
    Pure: it starts nothing, writes nothing and reads no file (the caller gives the readings)."""
    if not u.public:
        return 2, PRIVATE_REPO_NAMED, f"{PRIVATE_REPO_NAMED}: {NEXT_STEP[PRIVATE_REPO_NAMED]} (units.yaml: public: true)"
    decision, reason = units.provider_gate(u, PROVIDER)
    if decision != "yes":
        return 3, reason, f"{reason}: {GATE_NEXT_STEP[reason]}"
    reading = readings.get(PROVIDER)
    left = reading.left_uu if credits.usable(reading, today) else None
    decision, reason = units.stop_gate(u.providers[PROVIDER], left_uu=left)
    if decision == "no":
        return 2, reason, f"{reason}: {GATE_NEXT_STEP[reason]}"
    if decision == "ask":
        return 3, reason, f"{reason}: {GATE_NEXT_STEP[reason]}"
    if none_day == today and reading.read < today:
        return 2, NO_CREDITS, f"{NO_CREDITS}: {GATE_NEXT_STEP[NO_CREDITS]}"
    return None
