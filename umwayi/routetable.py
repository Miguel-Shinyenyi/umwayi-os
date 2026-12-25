"""G-0304 PR 1: the free CLI routes, as data.

One frozen entry per route. Nothing here starts a program. A route is disabled until two things exist: a
recorded probe (`.umwayi/probes.json`, written by `umwayi agent probe NAME`) and the owner's acceptance line
(`accept NAME` in `.umwayi/routes-accepted.txt`, typed by the owner). Anything unreadable or odd means disabled.

Every fact about a CLI that was not checked against that CLI's own --help on this machine is marked
`verified: False`. The table is a claim to test with a probe, never a fact to rely on.

The four existing platforms (claude-code, kiro, opencode, muse) stay in `agents.PLATFORMS` and are not here.
"""
from __future__ import annotations

import calendar
import dataclasses
import hashlib
import time
import json
import re
from dataclasses import dataclass
from pathlib import Path

NAME_RE = re.compile(r"[a-z][a-z0-9-]{1,31}")
DATA_USE = ("unverified", "no_training", "may_train", "local")
ROLES = ("builder", "reviewer", "guide", "tester")
PROBES_FILE = Path(".umwayi") / "probes.json"
ACCEPT_FILE = Path(".umwayi") / "routes-accepted.txt"
MAX_FILE = 256 * 1024


@dataclass(frozen=True)
class Route:
    name: str
    label: str
    command: str           # the one program word
    noninteractive: tuple  # argv words before the prompt
    roles: tuple
    limit_exit_codes: tuple  # exit codes that mean "limit reached"
    limit_patterns: tuple    # regexes over output; an unknown limit message counts as a limit in the switch (PR 2)
    reset_rule: str
    data_use: str            # one of DATA_USE
    verified: bool = False   # True only when every field was checked against the CLI's own --help
    modal_step: bool = False  # True: no probe until the Modal step (PR 4)
    # Model and effort (the owner, 2026-12-17: the best model at medium effort, free first, found by the sweep).
    model_flag: str = ""       # the CLI's own flag for a model, or "" when none was found in its help
    effort_flag: tuple = ()    # the CLI's own words for effort with `{effort}` in place of the level, or () for none
    effort: str = "medium"
    candidates: tuple = (None,)  # model ids in order, cheapest and most likely free first; None ends it: the CLI default
    prefix_len: int = 0        # leading words of `noninteractive` that stay BEFORE the model and effort flags
    effort_in_name: bool = False  # the model name carries its effort (agy): no effort flag is sent with such a name
    effort_needs_model: bool = False  # the effort flag is sent only with a named model (copilot: the default `auto` refuses it)
    # G-0345: what the shuffle must know about a CLI.
    lock_group: str = ""       # routes of one group share one program and never run at once ("" means no group)
    free: bool = True          # False: the CLI needs a paid plan (it can still be probed, the owner decides)
    headless_signin: bool = True  # False: the sign in needs a browser on the same machine, so it cannot be done on Modal
    signin: str = ""           # the CLI's own sign in command words, for the owner (never run by umwayi)
    # G-0373 (the CLI audit of 2026-12-20, read from each CLI's own --help): words sent with EVERY run (trust, no self update),
    # words for a read only role, and words a builder adds. A run with no role is read only: the probe asks one word.
    base_flags: tuple = ()
    readonly_flags: tuple = ()
    write_flags: tuple = ()


def _r(name, label, command, flags, roles, patterns, reset, data="unverified", codes=(), modal=False,
       model_flag="", effort_flag=(), candidates=(None,), prefix_len=0, effort_in_name=False, effort_needs_model=False,
       lock_group="", free=True, headless_signin=True, signin="", base=(), readonly=(), write=()):
    return Route(name, label, command, tuple(flags), tuple(roles), tuple(codes), tuple(patterns), reset, data,
                 False, modal, model_flag, tuple(effort_flag), "medium", tuple(candidates), prefix_len, effort_in_name,
                 effort_needs_model, lock_group, free, headless_signin, signin, tuple(base), tuple(readonly), tuple(write))


_ALL = ("builder", "reviewer", "guide", "tester")
# G-0454: Droid's free pool used up is answered `402 {"detail":"You're out of free usage. ...","title":"Payment Required","code":"free_droid_core_unavailable"}` with exit 2.
# That is a usage limit (the model rotation moves on, and when every model says it the helper is out for the day). A bare 402 counts only beside the word payment or usage.
_FREE_USED_UP = (r"(?i)out of free usage", r"(?i)free_droid_core_unavailable", r"(?i)payment required", r"(?is)\b402\b.{0,200}(payment|usage)", r"(?is)(payment|usage).{0,200}\b402\b")
_RATE = (r"(?i)rate.?limit", r"(?i)usage.?limit", r"(?i)quota", r"(?i)too many requests", r"\b429\b")  # G-0445: Droid says `"error_code":"usage_limit"`, with an underscore

# G-0543: Grok with no credit answers `API error (status 402 Payment Required): personal-team-blocked:spending-limit: You have run out of credits or need a Grok subscription`
# with exit 1 (grok 1.0.116, read on the Mac, 2026-12-23). That is a usage limit: the helper is out for its window and a guide is swapped, not a refused plan.
_GROK_NO_CREDIT = _FREE_USED_UP + (r"(?i)spending.?limit", r"(?i)run out of credits")

# G-0548 (Amazon Bedrock through the AWS CLI v2): an account quota or a throttle is a usage limit, like the others (AWS docs, read 2026-12-23:
# `ThrottlingException` is HTTP 429 "too many requests", `ServiceQuotaExceededException` a quota). The CLI itself retries three times first.
_BEDROCK_LIMIT = _RATE + (r"(?i)ThrottlingException", r"(?i)ServiceQuotaExceededException")

ROUTES = {
    "gemini": _r("gemini", "Gemini CLI", "gemini", ("-p",), _ALL, _RATE + (r"(?i)resource.?exhausted",),
                 "unverified: daily window", model_flag="-m",
                 candidates=("gemini-3.1-flash-lite", "gemini-3.5-flash", "gemini-2.5-pro", None),
                 base=("--skip-trust",)),  # G-0373: `gemini --help`: "Trust the current workspace for this session"
    "antigravity": _r("antigravity", "Antigravity CLI", "agy", ("-p",), ("reviewer", "guide", "tester"), _RATE,
                      "unverified", model_flag="--model", effort_flag=("--effort", "{effort}"),
                      candidates=("gemini-4-hydrogen-medium", "gemini-4-hydrogen-low", None), effort_in_name=True,
                      signin="agy login", readonly=("--mode", "plan")),  # G-0375: `agy --help` lists --mode (accept-edits, auto, plan); that plan is read only is unverified
    # G-0328: `--skip-git-repo-check` is listed by `codex exec --help` ("Allow running Codex outside a Git repository"); the probe
    # and a route in a scratch folder run outside one. The prompt is the positional argument, so stdin is not read.
    "codex": _r("codex", "Codex CLI", "codex", ("exec", "--skip-git-repo-check"), _ALL, _RATE + (r"(?i)usage limit",),
                "unverified: rolling window", model_flag="-m", effort_flag=("-c", "model_reasoning_effort={effort}"),
                prefix_len=1, base=("--color", "never")),  # G-0373: `codex exec --help` lists --color; -c has no other flag for effort
    "copilot": _r("copilot", "GitHub Copilot CLI", "copilot", ("-p",), _ALL, _RATE + (r"(?i)premium request",),
                  "unverified: monthly allowance", model_flag="--model", effort_flag=("--reasoning-effort", "{effort}"),
                  effort_needs_model=True, signin="copilot login --device-code",
                  base=("--no-auto-update", "--no-color", "--silent")),  # G-0373: all three are in `copilot --help`  # G-0328: `copilot --help`: levels depend on the model; the default `auto` refused `medium`
    "vibe": _r("vibe", "Mistral Vibe", "vibe", ("-p",), _ALL, _RATE, "unverified", model_flag="--model",
                effort_flag=("--thinking", "{effort}"), base=("--trust",)),  # G-0373: `vibe --help`: --thinking low|medium|high..., --trust
    "kimi": _r("kimi", "Kimi Code", "kimi", ("-p",), _ALL, _RATE, "unverified", model_flag="-m", signin="kimi login"),
    "hermes": _r("hermes", "Hermes Agent", "hermes", ("chat", "-q"), ("builder",), _RATE, "unverified", model_flag="-m",
                    effort_flag=("--reasoning", "{effort}"), prefix_len=1),
    "amp": _r("amp", "Amp", "amp", ("-x",), ("builder",), _RATE + (r"(?i)out of credits",), "unverified", model_flag="--model",
                effort_flag=("--effort", "{effort}"), signin="amp login",
                candidates=("openai/gpt-6-luna", "anthropic/claude-haiku-5-5", "anthropic/claude-sonnet-5-5", None)),
    "droid": _r("droid", "Droid", "droid", ("exec",), _ALL, _RATE + _FREE_USED_UP, "unverified", model_flag="-m", effort_flag=("-r", "{effort}"), prefix_len=1),
    # G-0345 (owner, 2026-12-19): Cursor and Grok are both kept and never run at once. Since 2026-12-19 the x.ai installer links
    # `grok`, `agent`, `gork` and `cursor-agent` to one shared program, so `agent-host` is one lock group. Every flag below is
    # from the CLI's own help read on 2026-12-19, not from a run: `verified` stays False until a probe answers.
    # G-0373: `agent --help`: -p has ALL tools (write and shell); `--mode ask` is read only, `--trust` trusts the folder, `--force`
    # allows commands, `--model` chooses a model. `grok --help`: `--always-approve` auto approves every tool, `--permission-mode plan`
    # is read only, `-m` is the model, `--reasoning-effort` the effort; `grok models` lists grok-4.7 (read on Modal, 2026-12-21).
    "cursor": _r("cursor", "Cursor CLI", "agent", ("-p",), _ALL, _RATE + (r"(?i)usage limit", r"(?i)model unavailable on free"), "unverified", lock_group="agent-host",
                 signin="agent login", model_flag="--model", base=("--trust", "--output-format", "text"),
                 readonly=("--mode", "ask"), write=("--force",)),
    "grok": _r("grok", "Grok CLI", "grok", ("--output-format", "json", "-p"), _ALL, _RATE + _GROK_NO_CREDIT, "unverified",
               lock_group="agent-host", signin="grok login --device-auth", model_flag="-m",
               effort_flag=("--reasoning-effort", "{effort}"), candidates=("grok-4.7", None),
               readonly=("--permission-mode", "plan"), write=("--always-approve",)),
    # Auggie needs a paid plan (Business, 2026-12-19): flagged `free: False`, probe only when the owner chooses.
    "auggie": _r("auggie", "Auggie CLI", "auggie", ("--mode", "json", "--print"), _ALL, _RATE, "unverified", free=False,
                 signin="auggie auth login --headless"),
    # Qwen's sign in is browser only and its OAuth needs a paid plan: not usable on Modal.
    "qwen": _r("qwen", "Qwen Code", "qwen", ("-p",), _ALL, _RATE, "unverified", free=False, headless_signin=False,
               signin="unknown"),
    # G-0548: Amazon Bedrock through `aws bedrock-runtime converse` (AWS CLI v2). Text only (no tools, so no builder), a paid route (`free=False`),
    # the model id is always named by the agent row (`models:` of agents.yaml), never here. Its sign in is `aws configure` (files under ~/.aws, no key in the
    # environment). The words are those of `aws bedrock-runtime converse help`; the prompt goes through a private file, `routeplatform.bedrock_argv`.
    "bedrock": _r("bedrock", "Amazon Bedrock (AWS CLI)", "aws", ("bedrock-runtime", "converse"), ("reviewer", "guide", "tester"), _BEDROCK_LIMIT,
                  "unverified: account quota window, probed after the default hour", model_flag="--model-id", free=False, signin="aws configure"),
    # G-0557: Aider as a builder harness on the Bedrock credits (G-0380). Never a reader: Aider edits files. The model id is named by the agent row
    # (`models:`), the argument list is `aiderbedrock.argv` and the prompt is in a private file, never in the list (`routeplatform.exec_argv`).
    "bedrock-aider": _r("bedrock-aider", "Aider on Amazon Bedrock", "aider", ("--message-file",), ("builder",), _BEDROCK_LIMIT,
                        "unverified: account quota window, probed after the default hour", model_flag="--model", free=False, signin="aws configure"),
    "ollama": _r("ollama", "Ollama (laptop)", "ollama", ("run", "qwen2.5-coder:7b"), ("reviewer", "tester"),
                 (r"(?i)out of memory", r"(?i)model.*not found"), "never: runs on this machine", data="local"),
    "ollama-modal": _r("ollama-modal", "Ollama on Modal", "ollama", ("run", "qwen2.5-coder:7b"), ("reviewer", "tester"),
                       _RATE, "hard cap on container hours (PR 4)", modal=True),
}


# CLIs that are known and are NOT routes: no print mode is documented, so they cannot take a run. Data only.
NOT_ROUTES = {
    "warp": "no print mode and no mcp add (device code sign in only), 2026-12-19",
    "freebuff": "no print mode documented, MCP only in the web app, 2026-12-19",
}


def lock_group_of(name) -> str:
    """The lock group of a route name ("" when it has none or the name is not a route). Never raises."""
    r = ROUTES.get(name) if isinstance(name, str) else None
    return r.lock_group if r is not None else ""


def validate(routes=None) -> list:
    """Problems in a route table, fail closed. Empty list means usable."""
    routes = ROUTES if routes is None else routes
    bad = []
    if not isinstance(routes, dict) or not routes:
        return ["the route table is empty or not a mapping"]
    for key, r in routes.items():
        where = "route %r" % (key,)
        if not isinstance(r, Route) or r.name != key or not NAME_RE.fullmatch(str(key)):
            bad.append("%s: name is not valid or does not match its key" % where)
            continue
        if not re.fullmatch(r"[a-z][a-z0-9-]*", r.command):
            bad.append("%s: command must be one plain word" % where)
        if not r.noninteractive or not all(isinstance(w, str) and w and " " not in w for w in r.noninteractive):
            bad.append("%s: noninteractive must be plain argv words" % where)
        if not r.roles or any(x not in ROLES for x in r.roles):
            bad.append("%s: roles must be from %s" % (where, ", ".join(ROLES)))
        if r.data_use not in DATA_USE:
            bad.append("%s: data_use must be one of %s" % (where, ", ".join(DATA_USE)))
        if not r.limit_patterns:
            bad.append("%s: a limit signal is required" % where)
        for p in r.limit_patterns:
            try:
                re.compile(p)
            except re.error:
                bad.append("%s: a limit pattern does not compile" % where)
        if not r.candidates or r.candidates[-1] is not None or len(r.candidates) > 4:
            bad.append("%s: candidates must end with None (the CLI default) and hold at most 4 entries" % where)
        for c in r.candidates[:-1]:
            if not isinstance(c, str) or not re.fullmatch(r"[A-Za-z0-9._/:-]{1,64}", c):
                bad.append("%s: a candidate model is not a plain id" % where)
        if r.candidates != (None,) and not r.model_flag:
            bad.append("%s: candidates need a model flag" % where)
        if r.effort_flag and (not all(isinstance(w, str) and w and " " not in w for w in r.effort_flag)
                              or not any("{effort}" in w for w in r.effort_flag)):
            bad.append("%s: effort_flag must be plain words with an {effort} place" % where)
        if r.effort != "medium":
            bad.append("%s: effort is medium" % where)
        if not isinstance(r.prefix_len, int) or not 0 <= r.prefix_len <= len(r.noninteractive):
            bad.append("%s: prefix_len is out of range" % where)
        if not isinstance(r.lock_group, str) or (r.lock_group and not NAME_RE.fullmatch(r.lock_group)):
            bad.append("%s: lock_group must be empty or a plain word" % where)
        for words in (r.base_flags, r.readonly_flags, r.write_flags):
            if not isinstance(words, tuple) or not all(isinstance(w, str) and w and " " not in w for w in words):
                bad.append("%s: base, read only and write flags must be plain argv words" % where)
        if not isinstance(r.free, bool) or not isinstance(r.headless_signin, bool) or not isinstance(r.signin, str):
            bad.append("%s: free and headless_signin are true or false, signin is text" % where)
        if r.verified and r.data_use == "unverified":
            bad.append("%s: verified cannot be true while data use is unverified" % where)
    for k in NOT_ROUTES:
        if k in routes:
            bad.append("%r is in NOT_ROUTES and in the table" % (k,))
    return bad


def extra_args(route, model) -> list:
    """The model and effort words for one candidate, in the CLI's own flags. A None model sends no model flag. Effort
    is sent when the CLI has an effort flag, except for a model whose name carries it (agy)."""
    words = []
    if model is not None and route.model_flag:
        words += [route.model_flag, model]
    if route.effort_flag and not (route.effort_in_name and model is not None) and not (route.effort_needs_model and model is None):
        words += [w.replace("{effort}", route.effort) for w in route.effort_flag]
    return words


def role_words(route, role) -> list:
    """G-0373: the words of a role. A builder gets the route's write words; every other role, and a run with no role (the probe),
    gets the read only words, so a reviewer or a probe never holds a tool it does not need."""
    return list(route.write_flags if role == "builder" else route.readonly_flags)


def command_argv(route, exe, model, prompt, role=None) -> list:
    """The whole argv: program, the leading subcommand words, the model and effort words, the always words, the role words, the
    rest, the prompt."""
    k = route.prefix_len
    return ([exe] + list(route.noninteractive[:k]) + extra_args(route, model) + list(route.base_flags) + role_words(route, role)
            + list(route.noninteractive[k:]) + [prompt])


def names() -> tuple:
    """Route names, sorted. Fails closed: an invalid table has no names."""
    return tuple(sorted(ROUTES)) if not validate() else ()


def get(name):
    """The route of this name or None."""
    return ROUTES.get(name) if isinstance(name, str) and not validate() else None


def _read_json(path: Path):
    try:
        if path.stat().st_size > MAX_FILE:
            return None
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else None
    except (OSError, ValueError):
        return None


PROBE_MAX_AGE_DAYS = 30


def table_hash(route) -> str:
    """A short hash of one route's table entry. A probe taken before the entry changed (a new flag, a new command) is
    stale: it says nothing about the route as it is now."""
    return hashlib.sha256(json.dumps(dataclasses.asdict(route), sort_keys=True, default=str).encode("utf-8")).hexdigest()[:16]


def record_sum(rec) -> str:
    """A hash of a probe record without its own `sum` field. It catches a hand edit or a copied record. It is not a
    signature (there is no secret): anyone who can write .umwayi can still recompute it. Cooperative, as stated in the
    known limits."""
    body = {k: v for k, v in rec.items() if k != "sum"}
    return hashlib.sha256(json.dumps(body, sort_keys=True, default=str).encode("utf-8")).hexdigest()[:16]


def stamp(rec, route) -> dict:
    """The record with the table hash and the sum added. The probe code writes only stamped records."""
    out = dict(rec)
    out["table"] = table_hash(route)
    out["sum"] = record_sum(out)
    return out


def _fresh(when) -> bool:
    try:
        then = calendar.timegm(time.strptime(when, "%Y-%m-%d"))
    except (TypeError, ValueError):
        return False
    return 0 <= time.time() - then <= PROBE_MAX_AGE_DAYS * 86400 + 86400


def probe_ok(root, name) -> bool:
    """A fresh, whole probe is recorded for this route as it is in the table now, and the program ran (not missing,
    not timed out). A record with no sum or a wrong sum (hand edited), taken against an older table entry (stale) or
    older than PROBE_MAX_AGE_DAYS counts as no probe (G-0308 point 4)."""
    route = get(name)
    data = _read_json(Path(root) / PROBES_FILE)
    rec = (data or {}).get("probes", {}).get(name) if data else None
    return (route is not None and isinstance(rec, dict) and rec.get("ran") is True and rec.get("timed_out") is False
            and rec.get("table") == table_hash(route) and rec.get("sum") == record_sum(rec) and _fresh(rec.get("when")))


def accepted(root, name) -> bool:
    """The owner's line `accept NAME` is in the acceptance file. Unreadable means no."""
    try:
        p = Path(root) / ACCEPT_FILE
        if p.stat().st_size > MAX_FILE:
            return False
        lines = p.read_text(encoding="utf-8").splitlines()
    except OSError:
        return False
    return ("accept " + name) in (ln.strip() for ln in lines)


def enabled(root, name) -> bool:
    """A route runs only with a known name, a valid table, a recorded probe and the owner's acceptance line."""
    r = get(name)
    if r is None or r.modal_step:
        return False
    return probe_ok(root, name) and accepted(root, name)
