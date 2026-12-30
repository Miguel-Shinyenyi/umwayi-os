"""Layer 10, parts 1 to 3: agents.yaml, the gate checks, the argument lists, and `agent run`.

    umwayi agent validate [--agents PATH]     every problem with a line number: 0 or 64
    umwayi agent list [--agents PATH]         the agents in the file: 0 or 64
    umwayi agent check NAME [--agents PATH]   can NAME be gated? 0 yes, 2 no, 64 usage
    umwayi agent run NAME (--prompt TEXT | --prompt-file PATH | -)
                                              start NAME once (Claude Code or Kiro): 0, 2, 3 or 64
    umwayi agent chat NAME [--agents PATH]    a chat on your terminal (transport cli), or umwayi's own
                                              ACP client for Kiro or Claude Code (transport acp): 0, 2, 3 or 64

`agent run` takes these steps in order and the first that fails ends it: read
agents.yaml and the prompt (64), the kill switch (3), the rules, action agent_run
(No 2, Ask me first 3 with one queue item), the run lock (3), every gate check
(2), the budget governor (units.yaml 64, its change entry 2, the limits 3, the
rules for budget_check, the telemetry receiver of a Claude Code start, the
reserve entry), the start entry, the start. While the agent runs, the kill
switch, the logbook and the per-run cap are checked every second and the
timeout is watched. After the agent is stopped, on every way out, the run is
settled with one `umwayi budget` entry (umwayi/budget.py, umwayi/telemetry.py). The agent is
stopped (SIGTERM to its process group, SIGKILL after 10 seconds) on every exit
path. Every start, end, stop and refusal is one logbook entry through the
checked append; the prompt and the conversation never are.

Before `agent run`, the gate checks run two short programs: the
agent's own version command (`claude -v`, `kiro-cli --version`) and the layer 9
hook script with a self-test event that every hook blocks before it reads a rule.
Both run with an argument list, never a shell, with a timeout and stdin given.

The argument lists the front door will use (parts 3 to 5) are built here, from the
fixed platform table and the validated fields only. Nothing from agents.yaml is
pasted into a string, and no list may hold a flag on FORBIDDEN_FLAGS.

Part 7a (10.R11): agents.yaml accepts claude-code with transport acp, and `agent check`
runs the gate checks of a Claude Code ACP chat (node, the pinned adapter in
adapters/claude_acp/, the bundled Claude Code version, sign-in by exit code, the hook),
each program with the allow-listed environment of child_env(). Part 7b: `agent chat`
starts [NODE, ADAPTER] with that environment, hands it the agent run hook and a
SessionStart canary in _meta of session/new, sends nothing of the owner before the canary
file exists, sets mode default, and stops its process group and every seen descendant.

The core knows where the layer 9 hook scripts and the adapter are, but never imports `adapters`.
See design.md (layer 10) and adapters/NOTES-layer10.md.
"""

from __future__ import annotations

import datetime as _dt
import hashlib
import uuid
import json
import os
import re
import secrets
import shutil
import signal
import stat
import subprocess
import sys
import tempfile
import threading
import time
from contextlib import ExitStack
from dataclasses import dataclass, field, replace
from pathlib import Path, PurePosixPath

from umwayi import __version__, acp, agentflags, aiderbedrock, bedrockgate, budget, clienable, codemap, confine, credits, harnesstest, headroom, helpersession, kill, limitwindows, logbook, logwrite, miniyaml, modelturn, muse, opencodesession, orient, proxyaccess, sessionledger, routeplatform, routetable, routetable, rules, runlock, seatbelt, sessionfacts, taskqueue, telemetry, toolcheck, trouble, units, usagepause, watched
from umwayi.errors import ConfigError, UmwayiError, UsageError

AGENTS_FILE = "agents.yaml"
MAX_FILE_BYTES = 64 * 1024
MAX_AGENTS = 50
MAX_PATH = 1024
MAX_PROMPT_BYTES = 100 * 1024
# W9.6: the three options of `agent run`. A model word and an effort level are the only new words an argument list may
# hold; both are checked here and again in _assert_allowed.
MODEL_RE = re.compile(r"[A-Za-z0-9._:/-]{1,64}")
CAP_RE = re.compile(r"[1-9][0-9]{0,8}")
EFFORTS = ("low", "medium", "high", "xhigh", "max")
MAX_HOOK_FILE_BYTES = 256 * 1024
VERSION_TIMEOUT = 10.0  # seconds for `claude -v` or `kiro-cli --version`
SELFTEST_TIMEOUT = 5.0  # seconds for the hook self-test
MAX_VERSION_OUTPUT = 4096  # bytes of version output that are looked at
DEFAULT_TIMEOUT_MINUTES = 60  # 30 until 2026-11-22: `goal approve` wants 1.5 times the task size, so a 30 minute task needed 45
CLAUDE_HOOK_TIMEOUT = 30  # seconds, in the --settings JSON (longer than the hook's own 10 s wait)

# The self-test event. Both layer 9 hooks block every event other than PreToolUse with
# exit 2 before they read rules.yaml, so this proves Python and the hook start, and logs nothing.
SELFTEST_INPUT = json.dumps({"hook_event_name": "UmwayiSelfTest", "tool_name": "x", "tool_input": {}}).encode("utf-8")
SELFTEST_EXIT = 2


@dataclass(frozen=True)
class Platform:
    name: str
    commands: tuple  # the only words `command` may be
    transports: tuple
    hook: str  # the layer 9 hook, relative to the umwayi-os checkout
    min_version: tuple
    version_flag: str
    why_version: str


def platform_names() -> tuple:
    """Every platform word the table knows: the four agent platforms, then the free routes (G-0304). The routes are
    disabled entries (umwayi/routetable.py); only the four can be an agent's platform."""
    return tuple(dict.fromkeys(tuple(PLATFORMS) + tuple(routetable.names())))  # G-0387: a route CLI is in both: named once


def _route_note(pname) -> str:
    """G-0308 point 7: the refusal names every platform word the table knows (platform_names()), so a route name is
    answered with where it can be used instead of a list that leaves it out."""
    if isinstance(pname, str) and pname in platform_names() and pname not in PLATFORMS:
        return f". {pname} is a free route, not an agent platform yet: it runs only through `agent probe`"
    return ". The free routes (" + ", ".join(routetable.names()) + ") are not agent platforms yet"


PLATFORMS = {
    "claude-code": Platform("claude-code", ("claude",), ("cli", "acp"), "adapters/claude_code/hook.py",
                            (2, 1, 295), "-v", "onFailure: block needs Claude Code 2.1.295 or later"),
    "kiro": Platform("kiro", ("kiro-cli",), ("cli", "acp"), "adapters/kiro/hook.py",
                     (2, 27, 1), "--version", "V3 headless runs load hooks from Kiro CLI 2.27.1"),
    # Part 8 (10.R13): OpenCode over ACP only. The "hook" is the layer 9 generic adapter, which the umwayi plugin
    # runs for every tool call (design.md part 8). 2.2.3 is the first release that honours every policy used.
    "opencode": Platform("opencode", ("opencode",), ("acp",), "adapters/stdio/hook.py",
                         (2, 2, 3), "--version", "integration.use, mcp.use and plugin.use need OpenCode 2.2.3 or later"),
    # M2 part 2, step 1 (docs/muse-start-design.md): Muse Code, checks only. `agent check` works; `agent run` and `agent chat` are refused until the
    # start is built (step 2). No minimum version is pinned until the real check (M3), and the hook is the generic adapter, as an assumption.
    "muse": Platform("muse", ("muse",), ("cli",), "adapters/stdio/hook.py", (0, 0, 0), "--version",
                     "no minimum version is pinned until the real check (M3)"),
}
# G-0387 (the owner, 2026-12-21): the route CLIs are agent platforms too, like OpenCode and Muse. One entry per CLI of the route table
# (umwayi/routeplatform.py); only the BUILT ones can be started, the rest are refused with a fixed sentence. A route run is cooperative:
# the hook is the generic adapter and no hook runs inside the CLI.
for _name in routeplatform.declared():
    PLATFORMS[_name] = Platform(_name, (routeplatform.command_of(_name),), ("cli",), "adapters/stdio/hook.py", (0, 0, 0), "--version",
                                "a route platform: no minimum version is pinned until a real check")
MUSE_NO_CHAT = "agent: a Muse chat is not built: `agent run` starts `muse exec` (M2 part 2, step 2); `agent chat` is refused. Nothing was started."
MUSE_VERSION_TIMEOUT = 15.0  # seconds for `muse --version`
MUSE_OUTPUT_MAX = 1024 * 1024  # bytes of a Muse run's standard output kept for the model_gone scan (the first 1 MiB; every byte still reaches the terminal)
_LAST_ROUTE = {}  # G-0430: how the last route run ended, as fixed facts: `limit` (True or False) and `klass` (a word of verdictwhy.EXIT_CLASSES or "usage_limit"); never text
ERR_SPOOL_MAX = 65536  # G-0430: the part of a route run's error stream that is read back (the rest is dropped)


def forget_route() -> None:
    _LAST_ROUTE.clear()


def last_route() -> dict:
    """G-0430: the facts of the last route run's end (`limit`, `klass`), for the callers that only see an exit code."""
    return dict(_LAST_ROUTE)


_QUIET = [0]  # G-0425 (Q-1181): a count of callers that do not want a Muse run's event lines in their own standard output
QUIET_LINE = "Muse run: %d event lines were read and not echoed."


class quiet_events:
    """A context for a caller that only warms a helper (orientation): inside it a Muse run is read and scanned as always but its raw
    event lines (JSON) are not written to standard output; one fixed line with a count is written instead. A reader of a run's
    standard output (the goal run, a judge) never uses it, so it still sees the events."""

    def __enter__(self):
        _QUIET[0] += 1
        return self

    def __exit__(self, *exc):
        _QUIET[0] = max(0, _QUIET[0] - 1)
        return False


# Part 7: Claude Code over ACP (10.R11). The adapter is a pinned npm package in adapters/claude_acp/,
# installed by the owner (`npm ci --ignore-scripts`); umwayi never runs npm. An ACP chat runs
# [NODE, ADAPTER]; `command: claude` stays for `agent run` and the cli chat.
CLAUDE_ACP_PACKAGE = "@agentclientprotocol/claude-agent-acp"
CLAUDE_ACP_VERSION = "0.101.0"  # also in adapters/claude_acp/package.json and its lockfile (a test checks)
NODE_MIN = (22, 0, 0)
CLAUDE_ACP_DIR = "adapters/claude_acp"
CLAUDE_ACP_PACKAGE_DIR = CLAUDE_ACP_DIR + "/node_modules/" + CLAUDE_ACP_PACKAGE
CLAUDE_ACP_ADAPTER = CLAUDE_ACP_PACKAGE_DIR + "/dist/index.js"
CLAUDE_ACP_CANARY = CLAUDE_ACP_DIR + "/canary.py"
NODE_COMMAND = "node"
SIGNIN_TIMEOUT = 15.0  # seconds for the login check (`auth status --json`)
# W59: `kiro-cli whoami` takes about 10 s on a Mac, so the Kiro login check waits longer. No answer in time is still a
# refusal (fail closed), and it is called what it is: no answer, not "not signed in".
KIRO_WHOAMI_TIMEOUT = 30.0
SIGNIN_TEXT = ("Sign in to Claude Code with your Claude subscription first (claude, then /login, choose the Claude "
               "account), then try again.")
CLAUDE_ACP_MODE = "default"  # sent with session/set_mode once the canary is seen
CANARY_TIMEOUT = 10  # seconds, the SessionStart canary hook's timeout in the inline settings
CANARY_PREFIX = "umwayi-canary-"
OPENCODE_CANARY_NAME = "canary"  # the file the umwayi plugin writes in the private folder (10.R13.10)
OPENCODE_CANARY_READ = 129  # bytes read of that file: the token is 32 characters, one more is already too many
OPENCODE_SIGN_IN = "Run opencode auth login first, then try again."
CLAUDE_ACP_PROBES = {  # the self-test programs after `node --version`, each [NODE, ADAPTER, *tail]
    "adapter version": ("--version",),
    "claude code version": ("--cli", "--version"),
    "login": ("--cli", "auth", "status", "--json"),
}
_NODE_VERSION = re.compile(rb"v(\d{1,6})\.(\d{1,6})\.(\d{1,6})\s*")

# The child environment of every Claude Code ACP program (10.R11.9): only these names, each only if
# set, then CLAUDE_AGENT_ACP_PROTOCOL=v1. Everything else is dropped, among them ANTHROPIC_API_KEY,
# ANTHROPIC_AUTH_TOKEN, ANTHROPIC_BASE_URL, CLAUDE_CODE_EXECUTABLE, CLAUDE_AGENT_LOGS, IS_SANDBOX,
# NODE_OPTIONS, NODE_PATH and every npm_config_*.
CHILD_ENV_NAMES = ("HOME", "USER", "LOGNAME", "PATH", "SHELL", "LANG", "LANGUAGE", "LC_ALL", "LC_CTYPE",
                   "LC_MESSAGES", "TZ", "TMPDIR", "XDG_CONFIG_HOME", "XDG_DATA_HOME", "XDG_CACHE_HOME",
                   "XDG_STATE_HOME", "XDG_RUNTIME_DIR", "CLAUDE_CONFIG_DIR",
                   "HTTPS_PROXY", "HTTP_PROXY", "NO_PROXY", "https_proxy", "http_proxy", "no_proxy",
                   "NODE_EXTRA_CA_CERTS", "SSL_CERT_FILE", "SSL_CERT_DIR")
CHILD_ENV_SET = {"CLAUDE_AGENT_ACP_PROTOCOL": "v1"}


MUSE_FIRST_MODEL = "muse-spark-1.3"  # G-0449: the standing Muse model, the first of a Muse turn when the agent names none
# G-0451 (owner, 2026-12-22: "claude and muse have specific models to stick to sonnet 5.5 and spark 1.3, change it to per agent"): a run of a
# Claude Code or Muse agent uses ITS entry's model and effort, with these words when the entry names none. A model or effort given at
# a goal's approval (`--model`, `--effort`) never overrides the pin of these two platforms.
PINNED_MODEL = {"claude-code": "claude-sonnet-5-5", "muse": MUSE_FIRST_MODEL}
PINNED_EFFORT = "medium"
PIN_ENV = "UMWAYI_PIN_MODELS"  # `1` (set by the container for the driver child): runs of these platforms use the pin; direct runs behave as before
ROUTE_DEFAULT_MODEL = "default"  # G-0444: the memory key of a route CLI's own model (no model flag), the first candidate of its turn


def _muse_word_ok(word) -> bool:
    try:
        muse.check_model(word)
        return True
    except ValueError:
        return False


def limit_line(name, text) -> str:
    """G-0531: the one fixed line a run that ended at its usage limit adds to its own output, so the goal loop (`umwayi/usagepause.py`)
    sees the limit of every platform (a route CLI's words, Muse's used up credits) and not only the phrases of Claude Code and
    OpenCode. It carries the return time the message named, when there is one (`usage limit reached|EPOCH`, read by `usagepause.seen`).
    Never any other text of the run."""
    try:
        until = limitwindows.parse_reset(text, time.time())
    except Exception:  # noqa: BLE001
        until = None
    mark = "|%d" % until if isinstance(until, int) and 10**9 <= until < 10**10 else ""
    return "Agent %s: usage limit reached%s" % (name, mark)


def claude_limit(platform, text) -> bool:
    """G-0532 (owner, 2026-12-23): True for a Claude Code run whose own words say its usage limit was reached (`You've hit your limit`,
    `usage limit reached|EPOCH`, read by `usagepause.seen`). Claude Code sets no used up flag and is no route CLI, so its limit was never
    written into the at-limit record that every role draw reads. Only the platform word and fixed patterns are used."""
    return platform == "claude-code" and usagepause.seen(text) is not None


def route_usage_limit(code) -> bool:
    """G-0444 (the owner, 2026-12-22: "a swap is triggered only by a model usage limit"): True only for a failed route run whose
    end class is `usage_limit`. A good exit, or any other class (no_login, bad_args, network, other), never moves a model."""
    return isinstance(code, int) and code != 0 and _LAST_ROUTE.get("klass") == "usage_limit"

# Part 7c (10.R12.6): credentials that would make a Claude Code run or cli chat pay by something other than the
# owner's Claude subscription. Removed from umwayi's environment for `agent run` and the cli chat; values never read.
CLAUDE_CREDENTIAL_ENV = ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "ANTHROPIC_BASE_URL", "CLAUDE_CODE_OAUTH_TOKEN",
                         "CLAUDE_CODE_OAUTH_REFRESH_TOKEN", "CLAUDE_CODE_OAUTH_SCOPES", "CLAUDE_CODE_USE_BEDROCK",
                         "CLAUDE_CODE_USE_VERTEX", "CLAUDE_CODE_USE_FOUNDRY", "ANTHROPIC_PROFILE",
                         "ANTHROPIC_FEDERATION_RULE_ID", "ANTHROPIC_ORGANIZATION_ID", "ANTHROPIC_IDENTITY_TOKEN_FILE")

# Part 7c (10.R12.3): the login check reads the exit code and these five fields of `auth status --json` and nothing else. The output
# also names the person (email, organisation); that is never read into anything.
LOGIN_FIELDS = ("loggedIn", "authMethod", "apiKeySource", "apiProvider", "subscriptionType")
MAX_LOGIN_OUTPUT = 64 * 1024  # bytes of `auth status --json` that are looked at
_PLAN = re.compile(r"^[a-z0-9 _-]{1,40}$")
_KEY_SOURCES = {"ANTHROPIC_API_KEY": "ANTHROPIC_API_KEY", "apiKeyHelper": "an apiKeyHelper",
                "env": "the environment"}
LOGIN_FIX_KEY = ("unset that variable in your shell, or remove apiKeyHelper or the env entry from your Claude Code "
                 "settings file, then try again. umwayi uses only your Claude subscription.")
LOGIN_FIX_CONSOLE = ("Console is API billing; sign in with your Claude account instead (claude, then /login, choose "
                     "the Claude account), then try again.")
LOGIN_FIX_PROVIDER = ("unset CLAUDE_CODE_USE_BEDROCK, CLAUDE_CODE_USE_VERTEX and CLAUDE_CODE_USE_FOUNDRY, and sign "
                      "out of any gateway, then try again. umwayi uses only your Claude subscription.")
LOGIN_UNCONFIRMED = "could not be confirmed (the login check gave no answer umwayi can read). " + SIGNIN_TEXT
# G-0059 build 3 (docs/seatbelt-signin-design.md, Q-s1): an agent with `token_env` may be paid by the owner's long-lived token. The owner
# measured `auth status --json` with that token on 2026-12-07 (fresh config folder, the five fields only, never the token): exit 0,
# loggedIn true, authMethod oauth_token, apiProvider firstParty, no apiKeySource and NO subscriptionType. Only exactly that is accepted, and
# only for such an agent; every other agent still refuses oauth_token. The plan word is fixed, because no plan is reported.
TOKEN_LOGIN_PLAN = "owner token"
TOKEN_LOGIN_DETAIL = ("the owner's token from claude setup-token pays (authMethod oauth_token, accepted only because this agent names "
                      "token_env; no plan is reported)")

# Part 7c-2 (10.R12.9): `umwayi agent login NAME`. The sign-in runs on the owner's terminal with no pipe to umwayi, so
# umwayi never sees its output, a URL, a code or a token; then the login check decides.
CLAUDE_LOGIN_TAIL = ("--cli", "auth", "login", "--claudeai")  # after [NODE, ADAPTER]; never another word
LOGIN_TIMEOUT = 600.0  # seconds: a fixed limit for one sign-in (timeout_minutes in agents.yaml is for agents)
# The names a browser sign-in needs, passed on top of child_env() and each only if set (design.md part 7c):
# the terminal, the browser opener (xdg-open and the desktop it hands over to) and the remote markers that switch
# the login to the manual URL and code. Never CLAUDE_CODE_OAUTH_REFRESH_TOKEN, CLAUDE_CODE_OAUTH_SCOPES or
# CLAUDE_CODE_REMOTE.
LOGIN_ENV_NAMES = ("TERM", "COLORTERM", "BROWSER", "DISPLAY", "WAYLAND_DISPLAY", "XDG_CURRENT_DESKTOP",
                   "XDG_DATA_DIRS", "DESKTOP_SESSION", "DBUS_SESSION_BUS_ADDRESS",
                   "SSH_TTY", "SSH_CONNECTION", "SSH_CLIENT", "NO_BROWSER")
# Never in any argument list (10.R12.9, 10.R12.13): another login method, a named account, a long-lived token,
# a sign-out, or a client that answers token requests. A word "WORD=..." counts too.
LOGIN_FORBIDDEN = ("--console", "--email", "--sso", "setup-token", "logout", "--license", "--identity-provider",
                   "--social", "--auth-method")
LOGIN_ONLY = ("agent login is only for platform claude-code with transport acp, or platform kiro. "
              "Nothing was started.")
LOGIN_ASK_RECOMMENDATION = ("Keep it stopped unless you want this agent signed in. To allow it, add a Yes rule for "
                            "agent_login to rules.yaml; answering this item does not start the login.")

# Part 7c-2 (10.R12.13): Kiro, subscription first as far as Kiro can be checked. Every Kiro login pays from the
# subscription's credits, but a key is a long-lived credential that may belong to another account: only the
# owner's own browser login is used. The value is never read.
KIRO_CREDENTIAL_ENV = ("KIRO_API_KEY",)
# W64 (10.R12.6, 10.R12.13): the owner's SSH agent. With these a helper could ask the owner's agent to sign or to log in
# somewhere as the owner. Removed from every helper environment umwayi builds; the allow lists never pass them.
AGENT_SOCKET_ENV = ("SSH_AUTH_SOCK", "SSH_AGENT_PID")
# G-0024: credentials of other services (code hosts, package registries, clouds, model providers). No helper start inherits
# one: claude_env, kiro_env and muse_env drop them, and keep_problem refuses them in `env_keep`. Values are never read.
OTHER_CREDENTIAL_ENV = ("GH_TOKEN", "GITHUB_TOKEN", "GH_ENTERPRISE_TOKEN", "GITHUB_ENTERPRISE_TOKEN", "GITLAB_TOKEN",
                        "NPM_TOKEN", "NODE_AUTH_TOKEN", "AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY", "AWS_SESSION_TOKEN", "AWS_BEARER_TOKEN_BEDROCK",
                        "GOOGLE_APPLICATION_CREDENTIALS", "AZURE_CLIENT_SECRET", "OPENAI_API_KEY", "HF_TOKEN",
                        "HUGGING_FACE_HUB_TOKEN", "MODAL_TOKEN_ID", "MODAL_TOKEN_SECRET")
KIRO_SIGNIN_TEXT = "Sign in to Kiro first (kiro-cli login), then try again."

# W78 step 2 (W41 A, W68 option 3): in `enforced` mode a start gets an allow list, not the owner's whole environment minus a
# deny list. The names below, each only if set, plus the names the owner lists in `env_keep` for that agent (names, never
# values), plus the run marker. A `cooperative` agent keeps the deny lists above and gets the marker only.
RUN_MARKER = "UMWAYI_RUN"
# Names the goal supervisor sets for its builder and tester (goalrun.py: no __pycache__ left in the worktree by a Python the
# helper runs). They are not secrets, and without them a read-only role changes the tree. Found by the first real run.
SUPERVISOR_ENV = ("PYTHONDONTWRITEBYTECODE",)
ENV_KEEP_MAX = 32
_ENV_NAME = re.compile(r"^[A-Za-z_][A-Za-z0-9_]{0,63}$")

# The built-in Kiro tool IDs the Kiro hook docs name (adapters/NOTES.md). Nothing else may be trusted.
KIRO_TOOL_IDS = ("read_file", "grep_search", "execute_bash", "execute_pwsh",
                 "fs_write", "fs_append", "str_replace", "delete_file")

# Never in an argument list (requirements 10.R5.7). Checked on every list that is built.
FORBIDDEN_FLAGS = ("--bare", "--dangerously-skip-permissions", "--allow-dangerously-skip-permissions",
                   "--setting-sources", "--trust-all-tools", "--cloud", "--bg")
FORBIDDEN_TEXT = ("bypassPermissions",)

# Part 8: OpenCode over ACP (10.R13, tasks 10.43 and 10.44; design.md part 8, facts in NOTES-layer10.md, 10.42).
# umwayi never installs OpenCode and never runs npm or Bun. Everything below is a pure function of its arguments.
OPENCODE_PLUGIN_DIR = "adapters/opencode/plugin"  # the umwayi plugin, written in 10.45
OPENCODE_CONFIG_VAR = "OPENCODE_CONFIG_CONTENT"  # the one OPENCODE_ name the child gets, set by umwayi
# The child environment of every OpenCode program (10.R13.4): the names of 10.R11.9 without the two Claude Code
# ones (CLAUDE_CONFIG_DIR, CLAUDE_AGENT_ACP_PROTOCOL), each only if set. Nothing else is passed: no provider key,
# no cloud variable, no OPENCODE_ name of the environment (G-0450: umwayi itself sets OPENCODE_DB to the agent's own database path; among them OPENCODE_API_KEY, OPENCODE_CONFIG, OPENCODE_CONFIG_DIR,
# OPENCODE_DB, OPENCODE_PASSWORD and OPENCODE_DISABLE_PROJECT_CONFIG), no NODE_OPTIONS, NODE_PATH or BUN_ name.
OPENCODE_ENV_NAMES = ("HOME", "USER", "LOGNAME", "PATH", "SHELL", "LANG", "LANGUAGE", "LC_ALL", "LC_CTYPE",
                      "LC_MESSAGES", "TZ", "TMPDIR", "XDG_CONFIG_HOME", "XDG_DATA_HOME", "XDG_CACHE_HOME",
                      "XDG_STATE_HOME", "XDG_RUNTIME_DIR",
                      "HTTPS_PROXY", "HTTP_PROXY", "NO_PROXY", "https_proxy", "http_proxy", "no_proxy",
                      "NODE_EXTRA_CA_CERTS", "SSL_CERT_FILE", "SSL_CERT_DIR")
# The routes (10.R13.6): provider -> (the integration.use resource that is allowed, the default base URL of a local
# server or None). The signed-out free tier is the bare `opencode`, so a signed-in Console account (opencode#ACCOUNT)
# is not used; a subscription sign-in is the connected-account form `NAME#*`, never the bare name, which is an
# environment key. A local provider gets settings.baseURL and nothing else: a `models` entry under a built-in
# local provider breaks the route (10.42, provider.no-route).
OPENCODE_ROUTES = {
    "opencode": ("opencode", None),
    "ollama": ("ollama", "http://127.0.0.1:11434/v1"),
    "lmstudio": ("lmstudio", "http://127.0.0.1:1234/v1"),
    "vllm": ("vllm", "http://127.0.0.1:8000/v1"),
    "openai": ("openai#*", None),
    "github-copilot": ("github-copilot#*", None),
    "amazon-bedrock": ("amazon-bedrock", None),  # G-0554: TRIAL, on by default since 2026-12-24 (owner; switch bedrock-opencode, word 0 turns it off), the listed models only (docs/bedrock-harnesses.md)
}
BEDROCK_OPENCODE = "amazon-bedrock"
BEDROCK_PLATFORMS = ("bedrock", "bedrock-aider")  # G-0557: the route platforms with an AWS login, a private prompt file and `models:` with no default (the Converse text route and the Aider route)
# G-0557: the ids that passed the 12 model file task on Modal (OpenCode 2.3.0, create ok.txt with tools, 2026-12-24, run by the owner), minus the ones the owner's price
# rule of 2026-12-24 takes out (output price at most US$2.50 per 1M tokens, so the free credits last). Anthropic stays refused by routeplatform.bedrock_refused.
# qwen.qwen3-32b-v1:0 failed the file task (it printed the tool call as text and wrote no file) and is refused here, see BEDROCK_OPENCODE_NO_TOOLS.
BEDROCK_OPENCODE_MODELS = ("openai.gpt-oss-20b-1:0", "openai.gpt-oss-120b-1:0", "qwen.qwen3-coder-next", "qwen.qwen3-next-80b-a3b", "minimax.minimax-m2.5",
                           "amazon.nova-lite-v1:0", "amazon.nova-micro-v1:0", "global.amazon.nova-2-lite-v1:0")
BEDROCK_OPENCODE_MAX_OUTPUT_USD = 2.50  # US$ per 1M output tokens
BEDROCK_OPENCODE_PRICE_REFUSED = {"global.moonshotai.kimi-k3.1": 20.00, "global.amazon.ergo-1.0": 3.00, "amazon.nova-pro-v1:0": 3.20}  # passed the file task, too dear
BEDROCK_OPENCODE_PRICE_LINE = "OpenCode Bedrock: model costs more than US$2.50 per 1M output tokens"
BEDROCK_OPENCODE_NO_TOOLS = ("qwen.qwen3-32b-v1:0",)  # still a guide and panel model of the text route
BEDROCK_OPENCODE_NO_TOOLS_LINE = "OpenCode Bedrock: this model has no tool use through Converse (it printed the tool call as text in the file task), so it is not used here"
# G-0554: the `permissions` entries added after the ask-for-everything entry of a Bedrock run (the last match wins). The read of an AWS credential path,
# a shell `git push`, any web fetch and any path outside the worktree are denied. The harness process itself still reads the credential chain: this is
# a tool level deny only (docs/bedrock-harnesses.md says what is not proven).
BEDROCK_OPENCODE_DENY = (
    ("read", "~/.aws/**"), ("read", "**/.aws/**"), ("read", "**/.aws/credentials"), ("read", "**/.aws/config"), ("read", "/logins/**"),
    ("shell", "git push*"), ("shell", "*git push*"),
    # G-0557: a shell line that names a credential place or prints the environment. A shell call is not a read call, so the read denies above do not stop
    # `cat ~/.aws/credentials`. The patterns are globs over the whole command line. They cannot stop a line that builds the name in pieces (`cat ~/.a""ws/c*`);
    # docs/bedrock-harnesses.md lists that as open.
    ("shell", "*.aws*"), ("shell", "*credentials*"), ("shell", "*/logins*"), ("shell", "*AWS_*"), ("shell", "*printenv*"), ("shell", "*environ*"),
    ("shell", "env"), ("shell", "env *"), ("shell", "* env"), ("shell", "* env *"), ("shell", "*;env*"), ("shell", "*|env*"), ("shell", "*&env*"),
    ("shell", "*$(env*"), ("shell", "*`env*"),
    ("webfetch", "*"),
    ("external_directory", "*"),
)
# G-0576 (owner, 2026-12-24: the Bedrock builders may take the other roles too): a row with `read_only: true` is a reader (tester, guide, judge). Its config
# denies every edit and write of the harness, so a reader cannot change the tree (the tree check of a read only role stays as the second line). The shell stays
# as the rules of the project allow it: a tester must run its targeted tests. On the real CLI (opencode 2.3.0, G-0581) one `edit` deny alone takes `edit` and `write` out of the tool list; `write` and `patch` stay as the second name of the same kind (docs/bedrock-harnesses.md).
BEDROCK_OPENCODE_READ_DENY = (("edit", "*"), ("write", "*"), ("patch", "*"))
JUDGE_NO_ROW = ("No queue item was added: this is a judge ask, and the start of a judge that the rules do not allow is no question for the owner. "
                "A judge needs no tool call: it answers with one verdict line. To seat this agent as a judge, add a Yes rule for agent_run of it (rules.yaml is an owner file).")  # G-0716q
READ_RUN_ENV = "UMWAYI_READ_RUN"  # G-0677p: set to 1 by the panel for a judge ask; a run that cannot write then takes the root lock shared
READ_ONLY_ONLY_LINE = "read_only is only for an OpenCode agent on the provider amazon-bedrock"
READ_ONLY_BUILDER_LINE = "is a read only agent (read_only: true), so it holds no builder seat"
FREE_OPENCODE_ROUTES = ("opencode",)  # the signed-out free tier: what is sent over it may be used by the provider (D-93). A local provider is not listed.
PRIVATE_REPO_NAMED = "private_repo_named"  # the fixed word of the refusal, the same as the Muse route (docs/muse-route-design.md)
OPENCODE_GO = "opencode-go"  # refused (OC13): its billing could not be told apart from Console credits (10.42)
OPENCODE_GO_TEXT = ("agent: provider opencode-go (OpenCode Go) is not offered yet: 10.42 could not tell its billing "
                    "apart from Console credits (design.md, OC13). Nothing was started.")
OPENCODE_PAYG_TEXT = ("the free tier (opencode), a local server (ollama, lmstudio, vllm) and a subscription sign-in "
                      "(openai, github-copilot) are offered; pay as you go is not offered, it waits for the budget "
                      "governor. Nothing was started.")
# The gate checks (10.R13.8, task 10.46). The managed places are module constants so that a test can point them at
# folders of its own: the real ones (/etc/opencode, the macOS folders) are never read by a test.
OPENCODE_VERSION_TIMEOUT = 15.0  # seconds for `opencode --version`
OPENCODE_MANAGED_DIRS = ("/etc/opencode", "/Library/Application Support/opencode")
OPENCODE_MANAGED_PLIST_ROOT = "/Library/Managed Preferences"
OPENCODE_MANAGED_PLIST = "ai.opencode.managed.plist"
OPENCODE_PROJECT_NAMES = ("opencode.json", "opencode.jsonc", ".opencode")  # from the workdir up to /
OPENCODE_GLOBAL_FILES = ("opencode.json", "opencode.jsonc")  # in $XDG_CONFIG_HOME/opencode, else ~/.config/opencode
OPENCODE_GLOBAL_ENTRIES = ("plugins", "plugin", "agents", "agent")  # entries of that folder that add code or agents
OPENCODE_GLOBAL_KEYS = ("permissions", "permission", "policies", "plugins", "plugin", "agents", "agent", "experimental",
                        "enabled_providers", "disabled_providers")  # quoted words in those files that can widen the gate
OPENCODE_MAX_GLOBAL_CONFIG = 1024 * 1024  # a larger global config file is refused unread
OPENCODE_MAX_SHOWN_NAMES = 5  # names of other files in the plugin folder that a refusal shows
_OPENCODE_PROVIDER = re.compile(r"^[a-z0-9][a-z0-9._-]{0,39}$")
_OPENCODE_MODEL = re.compile(r"^[a-z0-9][a-z0-9._-]{0,39}/[A-Za-z0-9][A-Za-z0-9._:/-]{0,119}$")
_OPENCODE_TOKEN = re.compile(r"^[A-Za-z0-9_-]{16,128}$")
# OpenCode replaces {env:NAME} and {file:PATH} in the inline config before it reads it (NOTES, Nov 11).
_OPENCODE_SUBSTITUTION = re.compile(r"\{(?:env|file):", re.IGNORECASE)

# G-0059 build 2 (docs/seatbelt-signin-design.md): the one variable name an agent may list in `token_env`; `env_keep` still refuses this name.
# Build 4: only a Seatbelt start passes it (token_pass below), and Seatbelt refuses every start until CHECKED_ON_MAC is set by the owner's check.
TOKEN_ENV_NAMES = ("CLAUDE_CODE_OAUTH_TOKEN",)
TOKEN_UNSET = "not signed in (token_env is set in agents.yaml but the variable is not set)"


def token_line(name: str) -> str:
    """The one fixed logbook line for a token variable passed to a helper: the NAME only, never a value, a length, a prefix or a hash."""
    if name not in TOKEN_ENV_NAMES:
        raise ValueError("not a token variable name")
    return f"token variable {name} passed to the helper (the name only; the value was not read)"


def seatbelt_start_here() -> bool:
    """True only where a helper may be started under Seatbelt: macOS, Seatbelt present, and CHECKED_ON_MAC set by the owner's check."""
    return confine.platform_is_not_linux() and seatbelt.start_allowed()[0]


def token_wanted(agent, seat: bool) -> bool:
    """G-0059 build 4: whether a start passes the owner's token variable. Only a Claude Code agent with `token_env` and `confine: true`, and
    only on a Seatbelt start (`seat`). The caller also requires a mode file that says `enforced`."""
    return (seat is True and getattr(agent, "platform", None) == "claude-code" and getattr(agent, "confine", False) is True
            and getattr(agent, "token_env", None) in TOKEN_ENV_NAMES)


def token_pass(environ, agent, seat: bool) -> dict:
    """{name: value} of the named token variable when `token_wanted` and the variable is set and not empty, else {}. The value is copied
    from `environ` into the child's environment and nothing else: it is never shown, logged, measured or hashed."""
    if not token_wanted(agent, seat):
        return {}
    name = agent.token_env
    value = environ.get(name)
    return {name: value} if isinstance(value, str) and value else {}


# G-0402 (owner word 2026-12-21: "Do you approve me building this credential change into PR 536, and adding token_env:
# CLAUDE_CODE_OAUTH_TOKEN to the Claude rows of agents.yaml? YES"): a COOPERATIVE CONTAINER start. The Modal slice has no Seatbelt and
# no confinement, so the Seatbelt rule above never passes the token there and every Claude gate ended `not signed in`. The slice sets the
# fixed word `UMWAYI_COOPERATIVE_CONTAINER=1` (deploy/container.py child_environ, only for the admin's project). Then, on Linux, a Claude
# Code agent that names `token_env: CLAUDE_CODE_OAUTH_TOKEN` takes that one variable, by name, in its gate check and its real start,
# with no `confine: true`. Nothing else is passed. The value is never shown, logged, measured or hashed.
COOPERATIVE_ENV = "UMWAYI_COOPERATIVE_CONTAINER"


def cooperative_container(environ) -> bool:
    """True only for the word `1` in `environ` on Linux. Anywhere else (the Mac, no word, any other word) it is False."""
    return (environ or {}).get(COOPERATIVE_ENV) == "1" and not confine.platform_is_not_linux()


def cooperative_token_wanted(agent, environ) -> bool:
    return (cooperative_container(environ) and getattr(agent, "platform", None) == "claude-code"
            and getattr(agent, "token_env", None) in TOKEN_ENV_NAMES)


def cooperative_token_pass(environ, agent) -> dict:
    """{name: value} of the named token variable for a cooperative container start of a Claude Code agent with `token_env`, when the
    variable is set and not empty, else {}. The value is copied into the child's environment and nothing else."""
    if not cooperative_token_wanted(agent, environ):
        return {}
    name = agent.token_env
    value = environ.get(name)
    return {name: value} if isinstance(value, str) and value else {}


def cooperative_line(agent_name: str) -> str:
    """The fixed line of a passed token: the agent's name and the word, never a value."""
    return f"Gate: claude token passed by name for {agent_name} (cooperative container)"


KEYS = ("name", "platform", "command", "transport", "workdir", "kiro_agent", "trust_tools",
        "max_turns", "timeout_minutes", "provider", "model", "env_keep", "confine", "token_env", "writes", "models",
        "fallback_models", "compaction", "max_tool_output_bytes", "session", "effort",
        "schema", "max_budget_usd", "system_text", "exclude_dynamic", "images", "add_dirs",
        "allowed_tools", "disallowed_tools", "permission_profile", "aliases", "read_only")
MAX_ALIASES = 4  # G-0321: old names of one agent, kept so an old goal file, queue row or vote still names it
MAX_MODELS = 8  # further models of an OpenCode agent
MAX_FALLBACK_MODELS = 4  # further models of a Muse agent, tried in turn when its model is gone
REQUIRED = ("name", "platform", "command", "workdir")
RUN, CHAT, LOGIN = "run", "chat", "login"  # LOGIN: `umwayi agent login NAME` (10.R12.9, part 7c-2)
CLI, ACP = "cli", "acp"

_NAME = re.compile(r"^[a-z][a-z0-9-]{0,31}$")
_KIRO_AGENT = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
_PLAIN_KEY = re.compile(r"^[A-Za-z_][A-Za-z0-9_]{0,39}$")
_YAML_LINE = re.compile(r"^line (\d+): (.*)$")
_VERSION = re.compile(rb"(\d{1,6})\.(\d{1,6})\.(\d{1,6})")


@dataclass(frozen=True)
class Agent:
    name: str
    platform: str
    command: str
    transport: str
    workdir: str
    kiro_agent: str | None = None
    trust_tools: tuple = ()
    max_turns: int | None = None
    timeout_minutes: int = DEFAULT_TIMEOUT_MINUTES
    line: int = 0
    provider: str | None = None  # platform opencode only (10.R13.2)
    model: str | None = None  # opencode (required: provider/model-id), muse or claude-code (optional); refused for the rest
    env_keep: tuple = ()  # W78 step 2: names (never values) an enforced start passes on besides the allow list
    confine: bool = False  # W78 step 6: an enforced `claude -p` run of this agent starts through Landlock (off by default)
    token_env: str | None = None  # G-0059 build 2: the NAME of the owner's token variable (docs/seatbelt-signin-design.md); build 4: token_pass
    writes: bool = False  # platform muse only (the owner, 2026-12-12): the run may write and run commands, behind the gate (a builder)
    models: tuple = ()  # platform opencode only (the owner, 2026-12-12): further models of the same provider, used in turn when one is used up
    # Try 7, Opt-2 to Opt-4. fallback_models: platform muse only, tried in turn when the agent's model is gone.
    # compaction, max_tool_output_bytes, session: platform muse only (session also claude-code). effort: the default
    # for platform muse (--reasoning-effort) and claude-code (--effort) when the task names none.
    fallback_models: tuple = ()
    compaction: str | None = None
    max_tool_output_bytes: int | None = None
    session: bool | None = None
    effort: str | None = None
    schema: bool = False  # muse or claude-code: the ask may carry a JSON schema (Opt-1)
    max_budget_usd: float | None = None  # claude-code only: --max-budget-usd (Opt-5)
    system_text: str | None = None  # claude-code only: file read as --append-system-prompt (Opt-6)
    exclude_dynamic: bool = False  # claude-code only: --exclude-dynamic-system-prompt-sections (Opt-6)
    images: tuple = ()  # muse only: --image paths (Opt-7)
    add_dirs: tuple = ()  # claude-code only: --add-dir folders (Opt-7)
    allowed_tools: tuple = ()  # claude-code only: --allowedTools (Opt-8)
    disallowed_tools: tuple = ()  # claude-code only: --disallowedTools (Opt-8)
    permission_profile: str | None = None  # muse only: --permission-profile (Opt-8)
    aliases: tuple = ()  # G-0321: old names of this agent (a rename keeps the history readable); `find` and `canonical` resolve them
    read_only: bool = False  # G-0576: an OpenCode row on Bedrock that holds the reader roles only (tester, guide, judge): every edit and write is denied in its config


@dataclass(frozen=True)
class Problem:
    line: int
    message: str

    def render(self) -> str:
        return f"line {self.line}: {self.message}"


@dataclass(frozen=True)
class Result:
    code: int
    lines: list


# ------------------------------------------------------------- part 1: the file


def check_name(name) -> str:
    if not isinstance(name, str) or not _NAME.match(name):
        raise UsageError("agent: the name must be a lowercase letter, then lowercase letters, digits and '-' (up to 32)")
    return name


def agents_path(root: Path, given: str | None) -> Path:
    return Path(given) if given else Path(root) / AGENTS_FILE


def read_file(path: Path) -> str:
    """The text of agents.yaml. Missing, a link, too big or not UTF-8: a config error (exit 64)."""
    shown = path.name
    try:
        st = os.lstat(path)
    except FileNotFoundError:
        raise ConfigError(f"agent: {shown} was not found") from None
    except OSError:
        raise ConfigError(f"agent: {shown} cannot be read") from None
    if stat.S_ISLNK(st.st_mode) or not stat.S_ISREG(st.st_mode):
        raise ConfigError(f"agent: {shown} must be a regular file, not a link or a folder")
    if st.st_size > MAX_FILE_BYTES:
        raise ConfigError(f"agent: {shown} is larger than {MAX_FILE_BYTES} bytes")
    try:
        data = path.read_bytes()
    except OSError:
        raise ConfigError(f"agent: {shown} cannot be read") from None
    if len(data) > MAX_FILE_BYTES:
        raise ConfigError(f"agent: {shown} is larger than {MAX_FILE_BYTES} bytes")
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        raise ConfigError(f"agent: {shown} is not valid UTF-8") from None


def _line_map(text: str) -> dict:
    """Where the top key, each agent and each agent key is, as 1-based line numbers.

    Only called after miniyaml.loads has accepted the text, so the structure is regular.
    """
    toks = miniyaml._tokenize(text)
    found: dict = {}
    if not toks:
        return found
    top = toks[0][0]
    i = 0
    while i < len(toks):
        ind, t, n = toks[i]
        kv = miniyaml._split_key(t) if ind == top and not miniyaml._is_item(t) else None
        if kv is None:
            i += 1
            continue
        found[(kv[0],)] = n
        i += 1
        if kv[0] != "agents":
            continue
        idx, item_ind = 0, None
        while i < len(toks) and (toks[i][0] > top or (toks[i][0] == top and miniyaml._is_item(toks[i][1]))):
            jind, jt, jn = toks[i]
            if miniyaml._is_item(jt) and (item_ind is None or jind == item_ind):
                item_ind = jind
                idx += 1
                found[("agents", idx)] = jn
                rest = jt[1:].strip()
                kv2 = miniyaml._split_key(rest) if rest else None
                if kv2:
                    found[("agents", idx, kv2[0])] = jn
            elif idx:
                kv2 = miniyaml._split_key(jt)
                if kv2 and jind > item_ind:
                    found.setdefault(("agents", idx, kv2[0]), jn)
            i += 1
    return found


def _key_text(key) -> str:
    return f"'{key}'" if isinstance(key, str) and _PLAIN_KEY.match(key) else "a key"


def _whole(value, low: int, high: int) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and low <= value <= high


def _real(path: str) -> str:
    return os.path.realpath(path)


def _inside(child: str, parent: str) -> bool:
    """True if child is parent or below it (both real paths)."""
    return child == parent or child.startswith(parent.rstrip("/") + "/")


def _workdir_problem(value, root_real: str) -> str | None:
    """None if workdir is acceptable, else what is wrong (never the value itself)."""
    if not isinstance(value, str) or not value:
        return "workdir must be an absolute path to a folder"
    if len(value) > MAX_PATH or not value.isprintable():
        return f"workdir must be a plain path of at most {MAX_PATH} characters"
    if not value.startswith("/"):
        return "workdir must be an absolute path (it starts with /)"
    if ".." in PurePosixPath(value).parts:
        return "workdir must not contain '..'"
    if not os.path.isdir(value):
        return "workdir must be an existing folder"
    real = _real(value)
    if _inside(real, root_real):
        return "workdir must not be the umwayi root or a folder inside it"
    if _inside(root_real, real):
        return "workdir must not contain the umwayi root"
    return None


def check_text(text: str, root: Path) -> tuple:
    """(list of Agent or None, problems). Every problem has a line number, never the text of a line."""
    try:
        data = miniyaml.loads(text)
    except miniyaml.YamlError as e:
        m = _YAML_LINE.match(str(e))
        return None, [Problem(int(m.group(1)), m.group(2)) if m else Problem(1, "the file cannot be read as YAML")]
    where = _line_map(text)
    root_real = _real(str(root))

    def line(*path) -> int:
        for k in range(len(path), 0, -1):
            if path[:k] in where:
                return where[path[:k]]
        return 1

    problems: list = []

    def problem(message: str, *path) -> None:
        problems.append(Problem(line(*path), message))

    if not isinstance(data, dict):
        return None, [Problem(1, "the file must be a mapping with one key, agents")]
    for key in data:
        if key != "agents":
            problem(f"{_key_text(key)} is not allowed at the top, only agents", key)
    items = data.get("agents")
    if "agents" not in data:
        problem("the file needs a list of agents")
        items = []
    elif not isinstance(items, list) or not items:
        problem("agents must be a list with at least one agent", "agents")
        items = []
    elif len(items) > MAX_AGENTS:
        problem(f"the file has at most {MAX_AGENTS} agents", "agents")

    parsed: list = []
    names: set = set()
    alias_rows: list = []
    for i, item in enumerate(items, 1):
        label = f"agent {i}"
        if not isinstance(item, dict):
            problem(f"{label} must be a mapping with name, platform, command and workdir", "agents", i)
            continue
        before = len(problems)
        for key in item:
            if key not in KEYS:
                problem(f"{label}: {_key_text(key)} is not allowed", "agents", i, key)
        for key in REQUIRED:
            if key not in item:
                problem(f"{label} needs {key}", "agents", i)
        name = item.get("name")
        if "name" in item:
            if not isinstance(name, str) or not _NAME.match(name):
                problem(f"{label}: name must be a lowercase letter, then lowercase letters, digits and '-' (up to 32)",
                        "agents", i, "name")
            elif name in names:
                problem(f"{label}: the name is used twice", "agents", i, "name")
            else:
                names.add(name)
        pname = item.get("platform")
        plat = PLATFORMS.get(pname) if isinstance(pname, str) else None
        if "platform" in item and plat is None:
            problem(f"{label}: platform must be one of: {', '.join(PLATFORMS)}" + _route_note(pname), "agents", i, "platform")
        cmd = item.get("command")
        if "command" in item and plat is not None and not (isinstance(cmd, str) and cmd in plat.commands):
            problem(f"{label}: command must be one word from the allow list for {plat.name}: "
                    f"{', '.join(plat.commands)} (no path, no arguments)", "agents", i, "command")
        # a platform with one possible transport (OpenCode: acp) does not need it written (OC17)
        transport = item.get("transport", plat.transports[0] if plat is not None and len(plat.transports) == 1 else CLI)
        if "transport" in item and transport not in (CLI, ACP):
            problem(f"{label}: transport must be cli or acp", "agents", i, "transport")
        elif plat is not None and transport not in plat.transports:
            problem(f"{label}: transport {transport} is not possible for {plat.name} "
                    f"(only {', '.join(plat.transports)})", "agents", i, "transport")
        if "workdir" in item:
            wrong = _workdir_problem(item["workdir"], root_real)
            if wrong:
                problem(f"{label}: {wrong}", "agents", i, "workdir")
        kiro_agent = item.get("kiro_agent")
        if "kiro_agent" in item:
            if pname != "kiro":
                problem(f"{label}: kiro_agent is only for platform kiro", "agents", i, "kiro_agent")
            elif transport == ACP:
                problem(f"{label}: kiro_agent cannot be used with transport acp", "agents", i, "kiro_agent")
            elif not isinstance(kiro_agent, str) or not _KIRO_AGENT.match(kiro_agent):
                problem(f"{label}: kiro_agent must be 1 to 64 letters, digits, '_' or '-'", "agents", i, "kiro_agent")
        tools = item.get("trust_tools", [])
        if "trust_tools" in item:
            if pname != "kiro":
                problem(f"{label}: trust_tools is only for platform kiro", "agents", i, "trust_tools")
            elif not isinstance(tools, list):
                problem(f"{label}: trust_tools must be a list of Kiro tool IDs", "agents", i, "trust_tools")
            else:
                bad = [t for t in tools if not (isinstance(t, str) and t in KIRO_TOOL_IDS)]
                if bad:
                    problem(f"{label}: trust_tools may only hold these tool IDs: {', '.join(KIRO_TOOL_IDS)}",
                            "agents", i, "trust_tools")
                elif len(set(tools)) != len(tools):
                    problem(f"{label}: trust_tools names a tool twice", "agents", i, "trust_tools")
        max_turns = item.get("max_turns")
        if "max_turns" in item:
            if pname not in ("claude-code", "muse"):  # for Muse it is the step cap, `--max-model-steps` (M2 part 2, step 2)
                problem(f"{label}: max_turns is only for platform claude-code", "agents", i, "max_turns")
            elif not _whole(max_turns, 1, 200):
                problem(f"{label}: max_turns must be a whole number from 1 to 200", "agents", i, "max_turns")
        timeout = item.get("timeout_minutes", DEFAULT_TIMEOUT_MINUTES)
        if "timeout_minutes" in item and not _whole(timeout, 1, 720):
            problem(f"{label}: timeout_minutes must be a whole number from 1 to 720", "agents", i, "timeout_minutes")
        confine = item.get("confine", False)
        if "confine" in item and not isinstance(confine, bool):
            problem(f"{label}: confine must be true or false", "agents", i, "confine")
        writes = item.get("writes", False)
        if "writes" in item:
            if pname != "muse" and not routeplatform.is_route_platform(pname):  # G-0387: a route platform builds with writes: true too
                problem(f"{label}: writes is only for platform muse or a route platform", "agents", i, "writes")
            elif not isinstance(writes, bool):
                problem(f"{label}: writes must be true or false", "agents", i, "writes")
        read_only = item.get("read_only", False)
        if "read_only" in item:
            if not (pname == "opencode" and item.get("provider") == BEDROCK_OPENCODE):  # G-0576: only an OpenCode row on Bedrock
                problem(f"{label}: {READ_ONLY_ONLY_LINE}", "agents", i, "read_only")
            elif not isinstance(read_only, bool):
                problem(f"{label}: read_only must be true or false", "agents", i, "read_only")
        if pname == "bedrock-aider" and writes is not True:  # G-0557: Aider edits files, so the row is a builder
            problem(f"{label}: {aiderbedrock.BUILDER_ONLY_LINE}", "agents", i, "writes")
        env_keep = item.get("env_keep", [])
        if "env_keep" in item:
            if not isinstance(env_keep, list):
                problem(f"{label}: env_keep must be a list of environment variable names", "agents", i, "env_keep")
            elif len(env_keep) > ENV_KEEP_MAX:
                problem(f"{label}: env_keep has at most {ENV_KEEP_MAX} names", "agents", i, "env_keep")
            elif len(set(map(str, env_keep))) != len(env_keep):
                problem(f"{label}: env_keep names a variable twice", "agents", i, "env_keep")
            else:
                for n in env_keep:
                    why = keep_problem(n)
                    if why:
                        problem(f"{label}: env_keep entry {n if isinstance(n, str) and _ENV_NAME.match(n) else '(not a name)'} {why}",
                                "agents", i, "env_keep")
                        break
        token_env = item.get("token_env")
        if "token_env" in item:
            if pname != "claude-code":
                problem(f"{label}: token_env is only for platform claude-code", "agents", i, "token_env")
            elif token_env not in TOKEN_ENV_NAMES:
                problem(f"{label}: token_env must be exactly {' or '.join(TOKEN_ENV_NAMES)}: a name, never a value", "agents", i, "token_env")
            elif confine is not True and not cooperative_container(os.environ):  # G-0402: or a cooperative Modal container, never anywhere else
                problem(f"{label}: token_env needs confine: true (the token is for a confined Seatbelt start)", "agents", i, "token_env")
        provider, model = item.get("provider"), item.get("model")
        if pname == "opencode":
            for key in ("provider", "model"):
                if key not in item:
                    problem(f"{label} needs {key}", "agents", i)
        else:
            if "provider" in item:
                problem(f"{label}: provider is only for platform opencode", "agents", i, "provider")
            if "model" in item and pname not in ("muse", "claude-code"):
                problem(f"{label}: model is only for platform opencode, muse or claude-code", "agents", i, "model")
        if pname == "muse" and "model" in item:
            try:
                muse.check_model(model)
            except ValueError:
                problem(f"{label}: {muse.MODEL_MESSAGE}", "agents", i, "model")
        elif pname == "claude-code" and "model" in item:
            try:
                check_model(model)
            except UsageError:
                problem(f"{label}: model must be 1 to 64 characters from letters, digits and . _ : / - "
                        "and must not start with '-'", "agents", i, "model")
        if pname == "opencode":
            # the shape only (OC16): whether a route is offered is decided at the start, with exit 2
            provider_ok = isinstance(provider, str) and _OPENCODE_PROVIDER.fullmatch(provider) is not None
            if "provider" in item and not provider_ok:
                problem(f"{label}: provider must be 1 to 40 lowercase letters, digits, '.', '_' or '-', "
                        "starting with a letter or a digit", "agents", i, "provider")
            if "model" in item:
                if not (isinstance(model, str) and _OPENCODE_MODEL.fullmatch(model)):
                    problem(f"{label}: model must be provider/model-id, for example ollama/qwen3-coder "
                            "(the provider part in lowercase)", "agents", i, "model")
                elif provider_ok and model.split("/", 1)[0] != provider:
                    problem(f"{label}: model must start with the same provider as provider, followed by '/'",
                            "agents", i, "model")
            if provider == BEDROCK_OPENCODE:  # G-0554: only the two ids, never an Anthropic one
                for m in [model] + (list(item["models"]) if isinstance(item.get("models"), list) else []):
                    if isinstance(m, str) and bedrock_opencode_refused(m):
                        problem(f"{label}: {bedrock_opencode_refused(m)}", "agents", i, "model")
                        break
        models = item.get("models")
        if "models" in item:
            if pname in routeplatform.MODEL_PLATFORMS:  # G-0444: the model words of a route CLI, in the CLI's own flag form
                if not (isinstance(models, list) and 0 < len(models) <= MAX_MODELS
                        and all(routeplatform.model_word_ok(m) for m in models) and len(set(models)) == len(models)):
                    problem(f"{label}: models must be a list of 1 to {MAX_MODELS} further model words of this CLI "
                            f"({routeplatform.MODEL_WORD_RULE}), each named once", "agents", i, "models")
                elif pname == "bedrock" and any(routeplatform.bedrock_refused(m) for m in models):  # G-0548/G-0549: only the owner's families, no Legacy, no Anthropic on the Bedrock route
                    problem(f"{label}: {next(x for x in map(routeplatform.bedrock_refused, models) if x)}", "agents", i, "models")
                elif pname == "bedrock-aider" and any(aiderbedrock.model_refused(m) for m in models):  # G-0557: the Anthropic line, the owner's families, then the two ids
                    problem(f"{label}: {next(x for x in map(aiderbedrock.model_refused, models) if x)}", "agents", i, "models")
            elif pname == "muse":  # G-0449: further Muse models, used only on a usage limit, after muse-spark-1.3
                if not (isinstance(models, list) and 0 < len(models) <= MAX_MODELS and len(set(map(str, models))) == len(models)
                        and all(isinstance(m, str) and _muse_word_ok(m) for m in models) and model not in models and MUSE_FIRST_MODEL not in models):
                    problem(f"{label}: models must be a list of 1 to {MAX_MODELS} further Muse model words ({muse.MODEL_MESSAGE}), "
                            f"each named once and none of them the model or {MUSE_FIRST_MODEL}", "agents", i, "models")
            elif pname != "opencode":
                problem(f"{label}: models is only for platform opencode, muse, {', '.join(routeplatform.MODEL_PLATFORMS)}", "agents", i, "models")
            elif not (isinstance(models, list) and 0 < len(models) <= MAX_MODELS
                      and all(isinstance(m, str) and _OPENCODE_MODEL.fullmatch(m) for m in models)
                      and len(set(models)) == len(models) and model not in models):
                problem(f"{label}: models must be a list of 1 to {MAX_MODELS} further models, each provider/model-id, "
                        "each named once and none of them the model", "agents", i, "models")
            elif any(m.split("/", 1)[0] != provider for m in models):
                problem(f"{label}: every one of models must start with the same provider as provider, followed by '/'",
                        "agents", i, "models")
        elif pname in BEDROCK_PLATFORMS:  # G-0548: Bedrock has no default model, so the row names every model id (the first is tried first)
            problem(f"{label}: models is required for platform {pname}: {routeplatform.BEDROCK_NO_MODEL_LINE}", "agents", i, "models")
        fallbacks = item.get("fallback_models")
        if "fallback_models" in item:
            if pname != "muse":
                problem(f"{label}: fallback_models is only for platform muse", "agents", i, "fallback_models")
            elif not (isinstance(fallbacks, list) and 1 <= len(fallbacks) <= MAX_FALLBACK_MODELS
                      and all(isinstance(m, str) for m in fallbacks)):
                problem(f"{label}: fallback_models must be a list of 1 to {MAX_FALLBACK_MODELS} model words",
                        "agents", i, "fallback_models")
            else:
                bad = False
                for m in fallbacks:
                    try:
                        muse.check_model(m)
                    except ValueError:
                        bad = True
                        break
                if bad:
                    problem(f"{label}: {muse.MODEL_MESSAGE}", "agents", i, "fallback_models")
                elif len(set(fallbacks)) != len(fallbacks):
                    problem(f"{label}: fallback_models names a model twice", "agents", i, "fallback_models")
        compaction = item.get("compaction")
        if "compaction" in item:
            if pname != "muse":
                problem(f"{label}: compaction is only for platform muse", "agents", i, "compaction")
            else:
                try:
                    muse.check_compaction(compaction)
                except ValueError:
                    problem(f"{label}: {muse.COMPACTION_MESSAGE}", "agents", i, "compaction")
        tool_bytes = item.get("max_tool_output_bytes")
        if "max_tool_output_bytes" in item:
            if pname != "muse":
                problem(f"{label}: max_tool_output_bytes is only for platform muse", "agents", i, "max_tool_output_bytes")
            else:
                try:
                    muse.check_tool_output_bytes(tool_bytes)
                except ValueError:
                    problem(f"{label}: {muse.TOOL_OUTPUT_MESSAGE}", "agents", i, "max_tool_output_bytes")
        session = item.get("session")
        if "session" in item:
            if pname not in ("muse", "claude-code", "kiro"):
                problem(f"{label}: session is only for platform muse, claude-code or kiro", "agents", i, "session")
            elif session is not True and session is not False:
                problem(f"{label}: session must be true or false", "agents", i, "session")
        effort = item.get("effort")
        if "effort" in item:
            if pname == "muse":
                try:
                    muse.check_effort(effort)
                except ValueError:
                    problem(f"{label}: {muse.EFFORT_MESSAGE}", "agents", i, "effort")
            elif pname == "claude-code":
                if effort not in EFFORTS:
                    problem(f"{label}: effort must be one of " + ", ".join(EFFORTS), "agents", i, "effort")
            else:
                problem(f"{label}: effort is only for platform muse or claude-code", "agents", i, "effort")
        if "schema" in item:
            if pname not in ("muse", "claude-code"):
                problem(f"{label}: schema is only for platform muse or claude-code", "agents", i, "schema")
            else:
                try:
                    agentflags.check_schema(item["schema"])
                except ValueError as e:
                    problem(f"{label}: {e}", "agents", i, "schema")
        if "max_budget_usd" in item:
            if pname == "muse":
                problem(f"{label}: Muse has no --max-budget-usd flag; the UU count after the run stays the cap",
                        "agents", i, "max_budget_usd")
            elif pname != "claude-code":
                problem(f"{label}: max_budget_usd is only for platform claude-code", "agents", i, "max_budget_usd")
            else:
                try:
                    agentflags.check_max_budget_usd(item["max_budget_usd"])
                except ValueError as e:
                    problem(f"{label}: {e}", "agents", i, "max_budget_usd")
        if "system_text" in item:
            if pname == "muse":
                problem(f"{label}: Muse lists no system prompt flag, so system_text is refused", "agents", i, "system_text")
            elif pname != "claude-code":
                problem(f"{label}: system_text is only for platform claude-code", "agents", i, "system_text")
            else:
                try:
                    agentflags.check_system_text(item["system_text"], root)
                except ValueError as e:
                    problem(f"{label}: {e}", "agents", i, "system_text")
        if "exclude_dynamic" in item:
            if pname != "claude-code":
                problem(f"{label}: exclude_dynamic is only for platform claude-code", "agents", i, "exclude_dynamic")
            else:
                try:
                    agentflags.check_exclude_dynamic(item["exclude_dynamic"])
                except ValueError as e:
                    problem(f"{label}: {e}", "agents", i, "exclude_dynamic")
        if "images" in item:
            if pname != "muse":
                problem(f"{label}: images is only for platform muse", "agents", i, "images")
            else:
                try:
                    agentflags.check_images(item["images"], root)
                except ValueError as e:
                    problem(f"{label}: {e}", "agents", i, "images")
        if "add_dirs" in item:
            if pname != "claude-code":
                problem(f"{label}: add_dirs is only for platform claude-code", "agents", i, "add_dirs")
            else:
                try:
                    agentflags.check_add_dirs(item["add_dirs"])
                except ValueError as e:
                    problem(f"{label}: {e}", "agents", i, "add_dirs")
        if "allowed_tools" in item or "disallowed_tools" in item:
            if pname != "claude-code":
                problem(f"{label}: allowed_tools and disallowed_tools are only for platform claude-code",
                        "agents", i, "allowed_tools" if "allowed_tools" in item else "disallowed_tools")
            else:
                try:
                    if "allowed_tools" in item:
                        other = item.get("disallowed_tools", [])
                        agentflags.check_allowed_tools(
                            item["allowed_tools"],
                            other if isinstance(other, list) else [])
                    if "disallowed_tools" in item:
                        agentflags.check_tool_names(item["disallowed_tools"])
                except ValueError as e:
                    problem(f"{label}: {e}", "agents", i, "allowed_tools" if "allowed_tools" in item else "disallowed_tools")
        if "permission_profile" in item:
            if pname != "muse":
                problem(f"{label}: permission_profile is only for platform muse", "agents", i, "permission_profile")
            else:
                try:
                    agentflags.check_permission_profile(item["permission_profile"])
                except ValueError as e:
                    problem(f"{label}: {e}", "agents", i, "permission_profile")
        aliases = item.get("aliases", [])
        if "aliases" in item:
            if not isinstance(aliases, list):
                problem(f"{label}: aliases must be a list of old agent names", "agents", i, "aliases")
                aliases = []
            elif len(aliases) > MAX_ALIASES:
                problem(f"{label}: aliases has at most {MAX_ALIASES} names", "agents", i, "aliases")
                aliases = []
            elif len(set(map(str, aliases))) != len(aliases):
                problem(f"{label}: aliases names one old name twice", "agents", i, "aliases")
                aliases = []
            elif any(not isinstance(a, str) or not _NAME.match(a) for a in aliases):
                problem(f"{label}: each alias must be a lowercase letter, then lowercase letters, digits and '-' (up to 32)",
                        "agents", i, "aliases")
                aliases = []
            elif name in aliases:
                problem(f"{label}: an alias is the agent's own name", "agents", i, "aliases")
                aliases = []
            else:
                alias_rows.append((i, aliases))
        if len(problems) == before:
            parsed.append(Agent(name, pname, cmd, transport, item["workdir"], kiro_agent,
                                tuple(tools) if isinstance(tools, list) else (), max_turns, timeout, line("agents", i),
                                provider if pname == "opencode" else None,
                                model if pname in ("opencode", "muse", "claude-code") else None,
                                tuple(env_keep) if isinstance(env_keep, list) else (), confine is True,
                                token_env if isinstance(token_env, str) and pname == "claude-code" else None,
                                writes is True and (pname == "muse" or routeplatform.is_route_platform(pname)),
                                tuple(models) if isinstance(models, list) and (pname in ("opencode", "muse") or pname in routeplatform.MODEL_PLATFORMS) else (),
                                tuple(fallbacks) if isinstance(fallbacks, list) and pname == "muse" else (),
                                compaction if isinstance(compaction, str) and pname == "muse" else None,
                                tool_bytes if isinstance(tool_bytes, int) and not isinstance(tool_bytes, bool)
                                and pname == "muse" else None,
                                session if pname in ("muse", "claude-code", "kiro") and session in (True, False) else None,
                                effort if pname in ("muse", "claude-code") and isinstance(effort, str) else None,
                                item.get("schema", False) is True,
                                float(item["max_budget_usd"]) if "max_budget_usd" in item else None,
                                item.get("system_text") if isinstance(item.get("system_text"), str) else None,
                                item.get("exclude_dynamic", False) is True,
                                tuple(item["images"]) if isinstance(item.get("images"), list) else (),
                                tuple(item["add_dirs"]) if isinstance(item.get("add_dirs"), list) else (),
                                tuple(item["allowed_tools"]) if isinstance(item.get("allowed_tools"), list) else (),
                                tuple(item["disallowed_tools"]) if isinstance(item.get("disallowed_tools"), list) else (),
                                item.get("permission_profile")
                                if isinstance(item.get("permission_profile"), str) else None,
                                tuple(aliases), read_only is True and pname == "opencode"))
    claimed: dict = {}
    for i, listed in alias_rows:  # an alias is not any agent's name and no two agents share one (G-0321)
        for a in listed:
            if a in names:
                problem(f"agent {i}: the alias {a} is the name of an agent", "agents", i, "aliases")
            elif a in claimed:
                problem(f"agent {i}: the alias {a} is already an alias of agent {claimed[a]}", "agents", i, "aliases")
            else:
                claimed[a] = i
    if problems:
        return None, sorted(problems, key=lambda p: p.line)
    return parsed, []


def _root(root) -> Path:
    r = Path(root)
    if not r.is_dir():
        raise UsageError("agent: the umwayi root (--root) must be an existing folder")
    return r.resolve()


def load(root, given: str | None = None) -> list:
    """Every agent, or a config error (exit 64) that says how many problems the file has. G-0715l: with the project's own agents file (no
    `given`), the agents of the elastic pool (`.umwayi/pool.json`, `umwayi/pool.py`) follow those of the file. No pool file or
    `UMWAYI_POOL=0`: the list of the file, as before. A fault in the pool leaves the list of the file."""
    found = load_file(root, given)
    if given is None:
        try:
            from umwayi import pool
            found = found + pool.agents(_root(root), found)
        except Exception:  # noqa: BLE001
            pass
    return found


def load_file(root, given: str | None = None) -> list:
    """The agents of the agents file only (no pool agents), or a config error (exit 64)."""
    root = _root(root)
    path = agents_path(root, given)
    agents, problems = check_text(read_file(path), root)
    if problems:
        raise ConfigError(f"agent: {path.name} has {len(problems)} problem(s), see 'umwayi agent validate'. "
                          "Nothing was started.")
    return agents


def find(agents: list, name: str) -> Agent:
    check_name(name)
    for a in agents:
        if a.name == name:
            return a
    for a in agents:  # G-0321: an old name of an agent finds that agent
        if name in a.aliases:
            return a
    raise UsageError(f"agent: there is no agent named {name} in the agents file")


def canonical(agents: list, name):
    """G-0321: the name the agents file gives this agent now. An old name (an alias) becomes its agent's name. A name that
    is already one, or that no agent knows, comes back as it came, so a caller keeps its own refusal for an unknown name."""
    if isinstance(name, str) and not any(a.name == name for a in agents):
        for a in agents:
            if name in a.aliases:
                return a.name
    return name


def validate_file(root, given: str | None = None) -> Result:
    """`umwayi agent validate`. Reads only. 0 when valid, 64 with every problem otherwise."""
    root = _root(root)
    path = agents_path(root, given)
    agents, problems = check_text(read_file(path), root)
    if problems:
        return Result(64, [f"problem: {p.render()}" for p in problems]
                      + [f"{len(problems)} problem(s) found in {path.name}"])
    names = ", ".join(f"{a.name} ({a.platform}, {a.transport})" for a in agents)
    return Result(0, [f"ok: {len(agents)} agent(s): {names}"])


def list_agents(root, given: str | None = None) -> Result:
    """`umwayi agent list`. Reads only and starts nothing."""
    agents = load(root, given)
    lines = [f"{a.name}  {a.platform}  {a.transport}  {a.command}  {a.workdir}" for a in agents]
    return Result(0, lines + [f"{len(agents)} agent(s). Nothing was started."])


# --------------------------------------------- part 2: argument lists (10.R5)


def umwayi_src() -> Path:
    """The umwayi-os checkout this package is in. The layer 9 hooks are found from here."""
    return Path(__file__).resolve().parents[1]


def hook_path(platform: str, src: Path | None = None) -> Path:
    return (src or umwayi_src()) / PLATFORMS[platform].hook


def claude_acp_path(relative: str, src: Path | None = None) -> Path:
    """A fixed path in adapters/claude_acp/ (the adapter, its package.json, the canary)."""
    return (src or umwayi_src()) / relative


def is_claude_acp(agent: Agent, mode: str | None) -> bool:
    """A Claude Code ACP chat: node and the pinned adapter, not `claude`. `agent run` stays `claude -p`."""
    return agent.platform == "claude-code" and agent.transport == ACP and mode != RUN


def child_env(environ) -> dict:
    """The allow-listed environment for every Claude Code ACP program (10.R11.9). Nothing else is passed."""
    env = {k: environ[k] for k in CHILD_ENV_NAMES if isinstance(environ.get(k), str)}
    env.update(CHILD_ENV_SET)
    return env


def claude_acp_session_meta(python: str, root: Path, folder: str, token: str, src: Path | None = None) -> dict:
    """The _meta of session/new for a Claude Code ACP chat (design.md part 7, 10.R11.4).

    The PreToolUse entry is the one `agent run` passes with --settings (the same claude_settings());
    the SessionStart canary writes FOLDER/TOKEN when command hooks from these settings run.
    """
    settings = json.loads(claude_settings(python, hook_path("claude-code", src), Path(root)))
    settings["hooks"]["SessionStart"] = [{"hooks": [{
        "type": "command", "command": python,
        "args": [str(claude_acp_path(CLAUDE_ACP_CANARY, src)), "--dir", folder, "--token", token],
        "timeout": CANARY_TIMEOUT,
    }]}]
    meta = {"claudeCode": {"options": {"allowDangerouslySkipPermissions": False, "settings": settings}}}
    text = json.dumps(meta)
    if any(t in text for t in FORBIDDEN_TEXT) or any(f in text for f in FORBIDDEN_FLAGS):
        raise RuntimeError("agent: the session settings held a forbidden word; nothing was started")
    return meta


def _canary_folder() -> str:
    """A private folder for one start's canary (mode 0700, made by tempfile). The only folder agents.py makes."""
    return tempfile.mkdtemp(prefix=CANARY_PREFIX)


def _remove_canary_folder(folder: str) -> None:
    """The canary folder goes on every way out. The only thing agents.py removes."""
    shutil.rmtree(folder, ignore_errors=True)


def login_env(environ) -> dict:
    """The environment of the claude.ai sign-in (10.R12.9): child_env() plus LOGIN_ENV_NAMES, each only if set."""
    env = child_env(environ)
    env.update({k: environ[k] for k in LOGIN_ENV_NAMES if isinstance(environ.get(k), str)})
    return env


def kiro_env(environ) -> dict:
    """umwayi's environment minus KIRO_API_KEY (10.R12.13) and the SSH agent names (W64), for every Kiro start,
    `whoami` and `login`."""
    return {k: v for k, v in environ.items()
            if k not in KIRO_CREDENTIAL_ENV and k not in AGENT_SOCKET_ENV and k not in OTHER_CREDENTIAL_ENV}


def route_env(environ) -> dict:
    """G-0387: the environment of a route platform start: umwayi's environment minus every credential name of the other platforms,
    the code hosts and the SSH agent (the same lists as `claude_env`, `kiro_env` and `muse_env`). A route CLI is signed in by its own
    login files, never by a key in the environment. Values are never read into a line."""
    return {k: v for k, v in environ.items()
            if k not in CLAUDE_CREDENTIAL_ENV and k not in KIRO_CREDENTIAL_ENV and k not in AGENT_SOCKET_ENV
            and k not in OTHER_CREDENTIAL_ENV}


def with_cwd_pwd(env: dict, cwd) -> dict:
    """G-0662: `Popen(cwd=...)` changes the folder but not `PWD`, so a helper started in a task worktree still read the `PWD` of the
    process that started umwayi (on Modal the empty `agentwork` folder) and a CLI that trusts `PWD` said the repository had no files.
    The child's `PWD` is the real folder it starts in. It only replaces a `PWD` that the env already holds: the allow lists decide which
    names a child gets, so this never adds one. A path that is not absolute leaves `env` as it was."""
    folder = os.fspath(cwd) if isinstance(cwd, (str, os.PathLike)) else ""
    if os.path.isabs(folder) and "PWD" in env:
        env["PWD"] = folder
    return env


PWD_FACT_LINE = "Agent %s: helper folder %s, PWD it was given %s, PWD it would have inherited %s."  # G-0670j (Q-1345): paths only, never a value of the environment other than PWD


def pwd_fact_line(name: str, before, env: dict, cwd):
    """G-0670j (Q-1345): the line that proves the G-0662 fix in a run: the folder the helper started in, the `PWD` it was given and the
    `PWD` the env held before `with_cwd_pwd`. None when `with_cwd_pwd` changed nothing (no `PWD` in the env, or the same folder)."""
    now = env.get("PWD")
    if before is None or now is None or before == now:
        return None
    return PWD_FACT_LINE % (name, os.fspath(cwd), now, before)


def can_login(agent: Agent) -> bool:
    """`umwayi agent login` is for a Claude Code agent with transport acp, or any Kiro agent."""
    return (agent.platform == "claude-code" and agent.transport == ACP) or agent.platform == "kiro"


def enforced_names(platform: str) -> tuple:
    """The names an `enforced` Claude Code or Kiro start passes (W78 step 2). The list of the ACP chat (10.R11.9) and the
    terminal names a chat needs. CLAUDE_CONFIG_DIR is Claude Code's own."""
    base = tuple(n for n in CHILD_ENV_NAMES if n != "CLAUDE_CONFIG_DIR")
    return base + ("TERM", "COLORTERM") + SUPERVISOR_ENV + (("CLAUDE_CONFIG_DIR",) if platform == "claude-code" else ())


def keep_problem(name) -> str | None:
    """None, or why a name may not be in `env_keep`: it is not a plain name, or it is one umwayi never passes (a credential
    the billing check relies on, the SSH agent, the telemetry names, its own marker and inline config)."""
    if not (isinstance(name, str) and _ENV_NAME.match(name)):
        return "is not a plain name of letters, digits and '_' (up to 64)"
    if (name in CLAUDE_CREDENTIAL_ENV or name in KIRO_CREDENTIAL_ENV or name in AGENT_SOCKET_ENV
            or name in OTHER_CREDENTIAL_ENV or name == RUN_MARKER
            or name == OPENCODE_CONFIG_VAR or name.startswith("UMWAYI_") or telemetry.removed(name)):
        return "is a name umwayi never passes to a helper"
    return None


def enforced_env(environ, agent) -> dict:
    """The `enforced` environment of a Claude Code or Kiro start: the allow list plus the agent's `env_keep`, each only if
    set. `environ` is not changed. A name that `keep_problem` refuses is never passed, even if the agent lists it."""
    names = enforced_names(agent.platform) + tuple(agent.env_keep)
    return {k: environ[k] for k in names if isinstance(environ.get(k), str) and (k in CHILD_ENV_NAMES or keep_problem(k) is None)}


def scrub_applies(root, agent_name, today) -> bool:
    """Whether a start takes the scrubbed environment (the allow list, `env_keep`, the run marker): only under a mode file that
    says `enforced` for the agent. No mode file (today's default) and a cooperative agent keep the old environment (W78 step 2).
    The default reads as enforced, but no part of enforced is built yet, so it is not applied to a start."""
    from umwayi import enforce  # late, because umwayi.enforce reads agents.yaml through this module
    return enforce.explicit_mode_of(root, agent_name, today=today) == enforce.ENFORCED


def with_run_marker(env: dict, run) -> dict:
    """Add UMWAYI_RUN=<run id> when the start has a run id (every `agent run` and chat has one). The run id is made by
    umwayi, never taken from the environment, so a planted UMWAYI_RUN is replaced."""
    env.pop(RUN_MARKER, None)
    if isinstance(run, str) and run:
        env[RUN_MARKER] = run
    return env


def claude_env(environ) -> dict:
    """umwayi's environment minus the credential names of 10.R12.6 and the SSH agent names (W64), for `agent run`
    and the cli chat of Claude Code.

    Every OTEL_* name, BETA_TRACING_ENDPOINT, CLAUDE_CODE_ENHANCED_TELEMETRY_BETA and CLAUDE_CODE_ENABLE_TELEMETRY
    are removed too (B.R2.2), so no export goes elsewhere; a start then adds telemetry.telemetry_env() for its own
    receiver.
    """
    return {k: v for k, v in environ.items()
            if k not in CLAUDE_CREDENTIAL_ENV and k not in AGENT_SOCKET_ENV and k not in OTHER_CREDENTIAL_ENV
            and not telemetry.removed(k)}


class OpenCodeRefused(RuntimeError):
    """An OpenCode environment or config cannot be made safely (10.R13.5, 10.R13.6). The text is fixed words plus,
    at most, a provider name that matched the plain pattern; it never holds a path, a token or file content. A
    start turns it into a refusal (exit 2) with nothing started; an unexpected error exits 2 as well."""


def _refuse(why: str):
    raise OpenCodeRefused(f"agent: {why} Nothing was started.")


def is_bedrock_route(agent) -> bool:
    """G-0557: this agent row runs on the Bedrock credits: the text route `bedrock`, the Aider route `bedrock-aider`, or OpenCode with the provider
    `amazon-bedrock`. The public mark, the provider of units.yaml and the 5 percent stop apply to all three alike."""
    platform = getattr(agent, "platform", None)
    return platform in bedrockgate.PLATFORMS or (platform == "opencode" and getattr(agent, "provider", None) == BEDROCK_OPENCODE)


def ledger_platform(agent) -> str:
    """G-0579: the platform word under which a run is reserved, settled and counted in the ledger. OpenCode on Bedrock (provider `amazon-bedrock`) is billed by
    tokens through the credential proxy, so it books as `bedrock` (reading tokens, the same model rate rows, the same credits and 5 percent stop). Every other
    row, a free OpenCode row and the Aider route (`bedrock-aider`, already a tokens platform of the stop) included, keeps its own platform word. The agent row
    itself is not changed: the checks `platform == "opencode"` and the CLI switch `bedrock-opencode` still see the row."""
    if getattr(agent, "platform", None) == "opencode" and getattr(agent, "provider", None) == BEDROCK_OPENCODE:
        return bedrockgate.PLATFORM
    return agent.platform


def bedrock_opencode_refused(model) -> str | None:
    """G-0554: the fixed refusal line for a model id of the OpenCode Bedrock route (the id after `amazon-bedrock/`, or a bare id), or None. The
    Anthropic and Legacy lines are those of routeplatform.bedrock_refused; an id that is not one of BEDROCK_OPENCODE_MODELS gives the not listed line."""
    bare = model.split("/", 1)[1] if isinstance(model, str) and model.startswith(BEDROCK_OPENCODE + "/") else model
    refused = routeplatform.bedrock_refused(bare)
    if refused:
        return refused
    if bare in BEDROCK_OPENCODE_PRICE_REFUSED:
        return BEDROCK_OPENCODE_PRICE_LINE
    if bare in BEDROCK_OPENCODE_NO_TOOLS:
        return BEDROCK_OPENCODE_NO_TOOLS_LINE
    if bare not in BEDROCK_OPENCODE_MODELS:
        return "OpenCode Bedrock: model ID is not one of " + ", ".join(BEDROCK_OPENCODE_MODELS)
    return None


def opencode_route_is_free(provider) -> bool:
    """True for a route over which the provider may use what is sent (the signed-out free tier). A local provider, an unknown name and a non-string are False."""
    return isinstance(provider, str) and provider in FREE_OPENCODE_ROUTES


def opencode_route(provider) -> tuple:
    """(the integration.use resource that is allowed, the default base URL or None) for an offered provider (10.R13.6).

    Pure. Console credits, provider API keys and every other provider are refused: pay as you go is not offered,
    and OpenCode Go waits for a sign-in that shows its billing (OC13).
    """
    if isinstance(provider, str) and provider in OPENCODE_ROUTES:
        return OPENCODE_ROUTES[provider]
    if provider == OPENCODE_GO:
        raise OpenCodeRefused(OPENCODE_GO_TEXT)
    shown = provider if isinstance(provider, str) and _OPENCODE_PROVIDER.fullmatch(provider) else "that provider"
    raise OpenCodeRefused(f"agent: provider {shown} is not offered: " + OPENCODE_PAYG_TEXT)


def opencode_env(environ, content) -> dict:
    """The allow-listed environment of every OpenCode program (10.R13.4), with the inline config as the one
    OPENCODE_ variable. `environ` is not changed. A planted OPENCODE_CONFIG_CONTENT is replaced, never passed on."""
    if not isinstance(content, str) or "\x00" in content:
        _refuse("the OpenCode inline config must be text without a NUL character.")
    env = {k: environ[k] for k in OPENCODE_ENV_NAMES if isinstance(environ.get(k), str)}
    env[OPENCODE_CONFIG_VAR] = content
    return env


def _opencode_path(label: str, value) -> str:
    text = os.fspath(value) if isinstance(value, (str, os.PathLike)) else None
    if not isinstance(text, str) or "\x00" in text or not os.path.isabs(text):
        _refuse(f"the {label} path for the OpenCode config must be an absolute path (not empty, no NUL character).")
    return text


def opencode_inline_config(agent: Agent, root, token, folder, python, src=None, no_ask: bool = False, bedrock=None) -> str:
    """The one JSON document umwayi passes in OPENCODE_CONFIG_CONTENT (10.R13.5, design.md "The inline config").

    Pure: the same agent, token and paths give the same bytes (sorted keys, compact, ASCII only), and nothing is
    read, checked or written. It holds `permissions` (ask for everything), `policies` (every provider and
    integration denied, then the agent's route allowed), `model`, `plugins` (the umwayi plugin with its three
    options) and, for a local route, `providers` with settings.baseURL only. Refuses (OpenCodeRefused) an agent that
    is not an OpenCode agent, a route that is not offered, a path that is not absolute, a token that is not plain,
    and any value that would hold {env: or {file:, because OpenCode would replace it.
    """
    if getattr(agent, "platform", None) != "opencode":
        _refuse("the OpenCode config is made only for an agent with platform opencode.")
    provider, model = agent.provider, agent.model
    if not (isinstance(provider, str) and _OPENCODE_PROVIDER.fullmatch(provider)):
        _refuse("the OpenCode agent has no valid provider.")
    if not (isinstance(model, str) and _OPENCODE_MODEL.fullmatch(model)) or model.split("/", 1)[0] != provider:
        _refuse("the OpenCode agent's model is missing, malformed or of another provider.")
    integration, url = opencode_route(provider)
    if provider == BEDROCK_OPENCODE:  # G-0554: the Anthropic line and the two ids, before anything is built
        refused = bedrock_opencode_refused(model)
        if refused:
            _refuse(refused)
    if not (isinstance(token, str) and _OPENCODE_TOKEN.fullmatch(token)):
        _refuse("the canary token must be 16 to 128 letters, digits, '_' or '-'.")
    root_text = _opencode_path("root", root)
    folder_text = _opencode_path("canary folder", folder)
    python_text = _opencode_path("Python", python)
    src_text = _opencode_path("umwayi source", src if src is not None else umwayi_src())
    hook = str(hook_path("opencode", Path(src_text)))
    plugin = str(Path(src_text) / OPENCODE_PLUGIN_DIR)
    config = {
        "permissions": [{"action": "*", "resource": "*", "effect": "ask"}],
        "policies": [
            {"action": "provider.use", "resource": "*", "effect": "deny"},
            {"action": "provider.use", "resource": provider, "effect": "allow"},
            {"action": "integration.use", "resource": "*", "effect": "deny"},
            {"action": "integration.use", "resource": integration, "effect": "allow"},
        ],
        "model": model,
        "plugins": [{"package": plugin, "options": {
            # `--no-ask` for a run (Q-0243, 2026-12-12): a run has nobody to ask, so the first gate's Ask me first is a
            # No there. Without it the call went on to the permission request, which knows only the kind of the call and
            # never its path: a rule that says Yes to the kind `edit` then let a write outside the folder through.
            "hook": [python_text, hook, "--root", root_text, "--platform", "opencode"] + (["--no-ask"] if no_ask is True else []),
            "canary": os.path.join(folder_text, "canary"),
            "token": token,
        }}],
    }
    if url is not None:
        config["providers"] = {provider: {"settings": {"baseURL": url}}}
    if provider == BEDROCK_OPENCODE:  # G-0554: profile and region are settings of the config, not environment words; no key, secret or token anywhere
        region, profile, proxy = (tuple(bedrock) + (None, None, None))[:3] if bedrock else (None, None, None)
        settings = {"region": region if isinstance(region, str) and routeplatform._REGION.fullmatch(region) else routeplatform.BEDROCK_REGION}
        # G-0560: the harness gets NO profile and no login folder, only the endpoint of the credential proxy (umwayi/proxyaccess.py). No proxy, no run.
        if not (isinstance(proxy, str) and proxyaccess.ENDPOINT.fullmatch(proxy)):
            _refuse(proxyaccess.NO_PROXY_LINE)
        settings["baseURL"] = proxy
        config["providers"] = {provider: {"settings": settings}}
        config["permissions"] += [{"action": a, "resource": r, "effect": "deny"} for a, r in BEDROCK_OPENCODE_DENY]
        if getattr(agent, "read_only", False) is True:  # G-0576: a reader row never edits or writes
            config["permissions"] += [{"action": a, "resource": r, "effect": "deny"} for a, r in BEDROCK_OPENCODE_READ_DENY]
    text = json.dumps(config, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
    if _OPENCODE_SUBSTITUTION.search(text):
        _refuse("the OpenCode config would hold '{env:' or '{file:' text, which OpenCode replaces with a variable or a "
                "file; use a path without it for umwayi, its root and the temporary folder.")
    return text


def login_check(code, out: bytes, token_login: bool = False) -> tuple:
    """(passed, detail, plan word or None) for `auth status --json` (10.R12.3, design part 7c). Pure.

    `token_login` (G-0059 build 3) is True only for an agent with `token_env`: then the measured token login (authMethod
    oauth_token, no apiKeySource, apiProvider firstParty or absent) passes with the fixed plan word TOKEN_LOGIN_PLAN.

    Only the five named keys of LOGIN_FIELDS are taken from the JSON; the dict is dropped on return and no other
    field is ever read. Every detail is fixed text plus, at most, a value from a fixed set.
    """
    if code is None:
        return False, "could not be confirmed (no answer within 15 s). " + SIGNIN_TEXT, None
    if not isinstance(out, bytes) or len(out) > MAX_LOGIN_OUTPUT:
        return False, LOGIN_UNCONFIRMED, None
    try:
        data = json.loads(out.decode("utf-8"))
    except (UnicodeDecodeError, ValueError, RecursionError):
        return False, LOGIN_UNCONFIRMED, None
    if not isinstance(data, dict):
        return False, LOGIN_UNCONFIRMED, None
    f = {k: data[k] for k in LOGIN_FIELDS if k in data}
    del data
    logged_in, method = f.get("loggedIn"), f.get("authMethod")
    if code != 0:
        if logged_in is False or method == "none":
            return False, "not signed in. " + SIGNIN_TEXT, None
        return False, LOGIN_UNCONFIRMED, None
    if logged_in is not True:
        return False, ("not signed in. " + SIGNIN_TEXT) if logged_in is False else LOGIN_UNCONFIRMED, None
    token = token_login and method == "oauth_token"  # G-0059 build 3: then the key source and provider checks below still apply
    if method != "claude.ai" and not token:
        if method == "api_key":
            return False, "an API key pays, not your Claude subscription; " + LOGIN_FIX_KEY, None
        if method == "api_key_helper":
            return False, "an apiKeyHelper in a settings file pays, not your Claude subscription; " + LOGIN_FIX_KEY, None
        if method == "oauth_token":
            return False, ("CLAUDE_CODE_OAUTH_TOKEN pays (a long-lived token from claude setup-token), which umwayi "
                           "does not use; " + LOGIN_FIX_KEY), None
        if method == "third_party":
            return False, "a cloud provider or gateway pays, not your Claude subscription; " + LOGIN_FIX_PROVIDER, None
        if method == "none":
            return False, "not signed in. " + SIGNIN_TEXT, None
        return False, LOGIN_UNCONFIRMED, None
    if "apiKeySource" in f:
        source = f["apiKeySource"]
        if source == "/login managed key":
            return False, "an API key from a Console login pays, not your Claude subscription. " + LOGIN_FIX_CONSOLE, None
        if isinstance(source, str) and source in _KEY_SOURCES:
            return False, (f"an API key from {_KEY_SOURCES[source]} pays, not your Claude subscription; "
                           + LOGIN_FIX_KEY), None
        if isinstance(source, str):
            return False, "an API key pays, not your Claude subscription; " + LOGIN_FIX_KEY, None
        return False, LOGIN_UNCONFIRMED, None
    if "apiProvider" in f and f["apiProvider"] != "firstParty":
        if isinstance(f["apiProvider"], str):
            return False, "a cloud provider or gateway pays, not your Claude subscription; " + LOGIN_FIX_PROVIDER, None
        return False, LOGIN_UNCONFIRMED, None
    if token:
        return True, TOKEN_LOGIN_DETAIL, TOKEN_LOGIN_PLAN
    plan = f.get("subscriptionType")
    if not (isinstance(plan, str) and _PLAN.match(plan)):
        return False, "no Claude subscription was reported. " + SIGNIN_TEXT, None
    return True, f"Claude subscription (plan: {plan})", plan


def probe_argv(node: str, adapter: Path, name: str) -> list:
    """The argument list of one self-test program of a Claude Code ACP chat (design.md, part 7)."""
    if name == "node version":
        return _assert_allowed([node, "--version"])
    return _assert_allowed([node, str(adapter), *CLAUDE_ACP_PROBES[name]])


# W41 B1 (W78 step 4): Claude Code's own sandbox for the shell calls it makes. An `enforced` start of a Claude Code agent passes these
# three keys with --settings and refuses to start without them. They are fixed here, never read from a file. umwayi reads
# its own settings text back and looks for a sandbox it can host; it does not test that the sandbox holds.
SANDBOX_SETTINGS = {"enabled": True, "failIfUnavailable": True, "allowUnsandboxedCommands": False}
SANDBOX_TOOLS = ("bwrap", "socat")  # Linux only; macOS has Seatbelt built in. The owner installs them; umwayi never does.
_platform = lambda: sys.platform  # a test replaces these two
_which = shutil.which


def sandbox_problem(settings_text: str) -> tuple | None:
    """None when `settings_text` (the --settings JSON that would be passed) holds exactly the fixed sandbox block and this
    machine can host it, else (reason, sentence) with the reason from enforce.REASONS: `profile` (the block is missing or
    unreadable), `platform` (not macOS or Linux), `dependency` (bwrap or socat is not on PATH)."""
    try:
        block = json.loads(settings_text).get("sandbox")
    except (ValueError, AttributeError):
        block = None
    if block != SANDBOX_SETTINGS:
        return "profile", "the Claude Code sandbox settings are missing or not the fixed ones in the --settings JSON"
    plat = _platform()
    if plat == "darwin":
        return None
    if not plat.startswith("linux"):
        return "platform", "Claude Code's sandbox runs only on macOS and Linux"
    missing = [t for t in SANDBOX_TOOLS if not _which(t)]
    if missing:
        return "dependency", (f"{' and '.join(missing)} not found on PATH. Install {'it' if len(missing) == 1 else 'them'} "
                              "yourself; umwayi installs nothing")
    return None


def claude_settings(python: str, hook: Path, root: Path, sandbox: bool = False, broker: tuple | None = None,
                    scope: str | None = None) -> str:
    """The --settings JSON for Claude Code, from a fixed template (design.md, layer 10). sandbox True (an `enforced` start,
    W41 B1) adds the fixed sandbox block. broker (socket path, run id) makes the hook ask the enforcement broker in place of
    `umwayi check` (W78 step 5)."""
    settings = {
        "disableAllHooks": False,
        "forceLoginMethod": "claudeai",  # 10.R12.7: a second line; the login check is the first
        "hooks": {"PreToolUse": [{"matcher": "*", "hooks": [{
            "type": "command", "command": python,
            "args": [str(hook), "--root", str(root)] + (["--broker", str(broker[0]), "--run", str(broker[1])] if broker else [])
                    + (["--scope", str(scope)] if scope else []),
            "timeout": CLAUDE_HOOK_TIMEOUT, "onFailure": "block",
        }]}]},
    }
    if sandbox:
        settings["sandbox"] = dict(SANDBOX_SETTINGS)
    return json.dumps(settings, separators=(",", ":"))


@dataclass(frozen=True)
class RunOptions:
    """--cap-uu, --model and --effort of `agent run` (W9.6). All None: the run is exactly what it was before."""
    cap_uu: int | None = None
    model: str | None = None
    effort: str | None = None

    @property
    def used(self) -> bool:
        return self.cap_uu is not None or self.model is not None or self.effort is not None

    def text(self) -> str:
        parts = [f"cap {self.cap_uu} UU" if self.cap_uu is not None else None,
                 f"model {self.model}" if self.model is not None else None,
                 f"effort {self.effort}" if self.effort is not None else None]
        return ", ".join(p for p in parts if p)


def check_model(model) -> str:
    if not isinstance(model, str) or not MODEL_RE.fullmatch(model) or model.startswith("-") \
            or any(t in model for t in FORBIDDEN_TEXT):
        raise UsageError("agent: --model must be 1 to 64 characters from letters, digits and . _ : / - "
                         "and must not start with '-'. Nothing was started.")
    return model


def check_effort(effort) -> str:
    if effort not in EFFORTS:
        raise UsageError("agent: --effort must be one of " + ", ".join(EFFORTS) + ". Nothing was started.")
    return effort


def check_muse_effort(effort) -> str:
    """An effort word handed to a Muse agent, on the command line or in agents.yaml: one of muse.EFFORTS."""
    try:
        muse.check_effort(effort)
    except ValueError:
        raise UsageError("agent: --effort must be one of " + ", ".join(muse.EFFORTS) + ". Nothing was started.") from None
    return effort


def session_id_for(task_id) -> str:
    """The stable `--session-id` of a run of one task: a UUID built from the task id's SHA-256 (the helpers want a UUID), so a
    rerun of the same task resumes the same session. The caller passes no id when it has no task id."""
    if not isinstance(task_id, str) or not task_id or "\x00" in task_id:
        raise UsageError("agent: the task id is text without a NUL character. Nothing was started.")
    return str(uuid.UUID(hashlib.sha256(task_id.encode("utf-8")).hexdigest()[:32]))


def fallback_line(name: str, old: str, new: str) -> str:
    """The one fixed line printed when a Muse run ends with its model gone and the next fallback model is tried."""
    return f"Agent {name}: model {old} is gone, trying {new}."


def checked_session(agent) -> bool | None:
    """The agent's `session` value, or a usage error for anything but True, False or absent (a hand-built agent
    bypasses the file check)."""
    sess = getattr(agent, "session", None)
    if sess is not None and sess is not True and sess is not False:
        raise UsageError("agent: session must be true or false. Nothing was started.")
    return sess


def check_options(agent: Agent, cap_uu=None, model=None, effort=None) -> RunOptions:
    """The options of one `agent run` as given on the command line (text), or a usage error (64) before anything is
    read or started. The cap against limits.per_run is checked by the caller that can read units.yaml."""
    cap = None
    if cap_uu is not None:
        if not isinstance(cap_uu, str) or not CAP_RE.fullmatch(cap_uu):
            raise UsageError("agent: --cap-uu must be a whole number of UU, at least 1. Nothing was started.")
        cap = int(cap_uu)
    if model is not None:
        check_model(model)
    if effort is not None:
        if agent.platform == "muse":
            check_muse_effort(effort)
        else:
            check_effort(effort)
            if agent.platform not in ("claude-code", "kiro"):
                raise UsageError(f"agent: --effort is not offered for a {agent.platform} agent. Nothing was started.")
    return RunOptions(cap, model, effort)


def check_prompt(prompt, platform: str) -> str:
    """A prompt that can be passed safely, or a usage error (exit 64)."""
    if not isinstance(prompt, str) or not prompt.strip():
        raise UsageError("agent: the prompt is empty")
    if "\x00" in prompt:
        raise UsageError("agent: the prompt must not contain a NUL character")
    if len(prompt.encode("utf-8")) > MAX_PROMPT_BYTES:
        raise UsageError(f"agent: the prompt is larger than {MAX_PROMPT_BYTES} bytes")
    if platform == "claude-code" and prompt.startswith("-"):
        raise UsageError("agent: a Claude Code prompt must not start with '-' "
                         "(the Claude Code docs do not say how to end the flags)")
    return prompt


def _assert_allowed(argv: list, skip: int | None = None, platform: str | None = None) -> list:
    """Every list passes through here. A forbidden flag is a bug: refuse to build the list.

    `platform` names the agent platform the list is built for. A `--model` value that fails
    `check_model` is tried against the longer Muse shape only when the platform is muse;
    callers that pass nothing get no fallback."""
    for i, word in enumerate(argv):
        if i == skip:
            continue  # the prompt is the owner's text, not a flag
        if not isinstance(word, str) or word in FORBIDDEN_FLAGS or any(t in word for t in FORBIDDEN_TEXT):
            raise RuntimeError("agent: an argument list held a forbidden flag; nothing was started")
        if word.split("=", 1)[0] in LOGIN_FORBIDDEN:
            raise RuntimeError("agent: an argument list held a forbidden login word; nothing was started")
        if word in ("--model", "--effort", "--reasoning-effort", "--context-compaction-strategy",
                       "--max-tool-output-bytes"):  # W9.6 and try 7: the only new words, each followed by a checked value
            value = argv[i + 1] if i + 1 < len(argv) and i + 1 != skip else None
            try:
                if word == "--model":
                    try:
                        check_model(value)
                    except UsageError:
                        if platform != "muse":
                            raise
                        muse.check_model(value)  # a Muse word is longer and has no slash or colon
                elif word in ("--effort", "--reasoning-effort"):
                    if word == "--reasoning-effort" and platform != "muse":
                        raise RuntimeError("agent: an argument list held a model or effort that is not allowed; "
                                           "nothing was started")
                    try:
                        check_effort(value)
                    except UsageError:
                        if platform != "muse":
                            raise
                        muse.check_effort(value)  # a Muse word has its own effort scale
                elif word == "--context-compaction-strategy":
                    if platform != "muse" or value not in muse.COMPACTION_STRATEGIES:
                        raise RuntimeError("agent: an argument list held a compaction strategy that is not allowed; "
                                           "nothing was started")
                else:  # --max-tool-output-bytes: the digits of the agent file number, checked again
                    if platform != "muse" or not isinstance(value, str) or not value.isdigit() or len(value) > 8:
                        raise RuntimeError("agent: an argument list held a tool output byte count that is not allowed; "
                                           "nothing was started")
                    muse.check_tool_output_bytes(int(value))
            except (UsageError, ValueError):
                raise RuntimeError("agent: an argument list held a model or effort that is not allowed; "
                                   "nothing was started") from None
    return argv


def build_argv(agent: Agent, mode: str, command_path: str, root: Path, python: str,
               prompt: str | None = None, src: Path | None = None, model: str | None = None,
               effort: str | None = None, sandbox: bool = False, broker: tuple | None = None, scope: str | None = None,
               task_id: str | None = None,
               schema: dict | None = None, session=None, bedrock: tuple | None = None) -> tuple:
    """(argument list, stdin text or None). The only place an agent's command line is made.

    `bedrock` (G-0548) is `(messages_file, region, profile)` of a Bedrock run: the private file that holds the prompt, the AWS region and the profile name or None. With None a
    preview shows a placeholder file; the prompt is never in the list.

    model and effort (W9.6) are for `agent run` of Claude Code and Kiro, and effort also of Muse; None adds nothing.
    The agent's own `model` (Muse, Claude Code) and `effort` (Muse, Claude Code) are the default when the task names
    none. `task_id` names the goal task of the run: with `session: true` the argv carries a stable `--session-id`
    built from it, so a rerun of the same task can resume; no id is carried when the caller passes none.
    `session` (the owner, 2026-12-18) is the helper's session of `umwayi/helpersession.py` (one per helper and project, for
    every role): its `flags` replace the per task id words, and `session: false` on the agent still wins.
    schema (Opt-1) is the JSON schema dict of the ask; with `schema: true` on the agent it adds
    `--output-schema` (Muse) or `--json-schema`/`--output-format` (Claude Code), else nothing."""
    if mode not in (RUN, CHAT, LOGIN):
        raise UsageError("agent: the mode must be run, chat or login")
    if agent.platform == "muse":  # M2 part 2, step 2: a run is `muse exec`, the prompt last; never a chat, a login or a flag of the owner's
        if mode != RUN or model is not None:
            raise UsageError(MUSE_NO_CHAT if mode == CHAT else "agent: Muse takes no login or model option here. Nothing was started.")
        if getattr(agent, "max_budget_usd", None) is not None:
            raise UsageError(agentflags.MUSE_NO_BUDGET)
        eff = effort if effort is not None else getattr(agent, "effort", None)
        if eff is not None:
            try:
                muse.check_effort(eff)
            except ValueError as e:
                raise UsageError(f"agent: {e}. Nothing was started.") from None
        sess = checked_session(agent)
        sid = session_id_for(task_id) if sess is True and task_id is not None else None
        if session is not None and sess is not False and session.flags:
            sid = session.flags[-1]  # Muse takes --session-id only: the helper's own id
        try:
            argv = muse.exec_argv(agent.max_turns, prompt if prompt is not None else "", command_path,
                                  write=getattr(agent, "writes", False) is True, model=getattr(agent, "model", None),
                                  effort=eff, compaction=getattr(agent, "compaction", None),
                                  max_tool_output_bytes=getattr(agent, "max_tool_output_bytes", None),
                                  session_id=sid, no_session_log=sess is False,
                                  extra=tuple(agentflags.muse_extra(agent, root, schema)))
        except muse.MuseRefused as e:
            raise UsageError(f"agent: {e}. Nothing was started.") from None
        except ValueError as e:
            raise UsageError(f"agent: {e}. Nothing was started.") from None
        return _assert_allowed(argv, skip=len(argv) - 1, platform=agent.platform), None
    if routeplatform.is_route_platform(agent.platform):  # G-0387: a route CLI run, the prompt last; never a chat, a login or a flag of the owner's
        if mode != RUN or model is not None or effort is not None:
            raise UsageError("agent: a route platform takes no chat, login, model or effort option here. Nothing was started.")
        if not routeplatform.is_startable(agent.platform):  # G-0391: a trial CLI starts too
            raise UsageError(routeplatform.refusal(agent.platform))
        sid = (getattr(session, "record", None) or {}).get("cli_id") if session is not None and checked_session(agent) is not False else None
        resume = bool(session is not None and getattr(session, "resume", False) and isinstance(sid, str) and sid)
        try:
            argv = routeplatform.exec_argv(agent.platform, command_path, prompt if prompt is not None else "", sid, resume,
                                           write=getattr(agent, "writes", False) is True,
                                           shell_allow=os.environ.get("UMWAYI_TESTER_SHELL") if getattr(agent, "writes", False) is not True else None,  # G-0672: the tester's named test command
                                           model=getattr(agent, "model", None) or (agent.models[0] if agent.platform in BEDROCK_PLATFORMS and agent.models else None),  # G-0548: a preview names the first id of the row
                                           messages_file=bedrock[0] if bedrock else None, region=bedrock[1] if bedrock else None,
                                           profile=bedrock[2] if bedrock and len(bedrock) > 2 else None)
        except ValueError as e:
            raise UsageError(str(e)) from None
        if agent.platform in routeplatform.FILE_PROMPT:  # G-0548: the prompt is in a file, so no word of the list is a free text
            return _assert_allowed(argv, platform=agent.platform), None
        return _assert_allowed(argv, skip=len(argv) - 1, platform=agent.platform), None
    if (model is not None or effort is not None) and (mode != RUN or agent.platform not in ("claude-code", "kiro")):
        raise UsageError("agent: --model and --effort are only for agent run of a Claude Code or Kiro agent")
    extra = []
    if model is not None:
        extra += ["--model", check_model(model)]
    elif mode == RUN and agent.platform == "claude-code" and getattr(agent, "model", None) is not None:
        extra += ["--model", check_model(agent.model)]  # the file model; an explicit --model wins
    if effort is not None:
        extra += ["--effort", check_effort(effort)]
    elif mode == RUN and agent.platform == "claude-code" and getattr(agent, "effort", None) is not None:
        extra += ["--effort", check_effort(agent.effort)]  # the file effort; an explicit --effort wins
    # The session words come right after the settings, before --max-turns, --model, --effort and the prompt, so the tail of the
    # argv (the options the callers and tests pin) is the same with or without a session.
    session_words = []
    if mode == RUN and agent.platform == "claude-code" and session is not None and checked_session(agent) is not False:
        session_words += list(session.flags)  # one session per helper and project: --session-id the first time, --resume after
    elif mode == RUN and agent.platform == "claude-code" and checked_session(agent) is not None:
        if agent.session is True:
            if task_id is not None:
                session_words += ["--session-id", session_id_for(task_id)]
        else:
            session_words += ["--no-session-persistence"]
    root = Path(root)
    if mode == LOGIN:  # the sign-in, never an agent (10.R12.9, 10.R12.13)
        if agent.platform == "claude-code" and agent.transport == ACP:
            return _assert_allowed([command_path, str(claude_acp_path(CLAUDE_ACP_ADAPTER, src)),
                                    *CLAUDE_LOGIN_TAIL], platform=agent.platform), None
        if agent.platform == "kiro":
            return _assert_allowed([command_path, "login"], platform=agent.platform), None
        raise UsageError(LOGIN_ONLY)
    if agent.platform == "opencode":  # the chat and (W9.13) a run: always `opencode acp`, never `opencode run`, never a shell  # G-0674a (F11, Q-1339): so `opencode run --session` is never started; the session is `session/load` over ACP (`_acp_run`, `opencodesession`)
        return _assert_allowed([command_path, "acp"], platform=agent.platform), None
    if is_claude_acp(agent, mode):
        # command_path is node here; the adapter is the fixed path, never looked up through PATH or npx
        return _assert_allowed([command_path, str(claude_acp_path(CLAUDE_ACP_ADAPTER, src))],
                               platform=agent.platform), None
    if agent.platform == "claude-code":
        settings = claude_settings(python, hook_path("claude-code", src), root, sandbox=sandbox, broker=broker, scope=scope)
        if mode == RUN:
            argv = [command_path, "-p", "--permission-mode", "default", "--settings", settings, *session_words]
            if agent.max_turns is not None:
                argv += ["--max-turns", str(agent.max_turns)]
            argv += extra
            try:
                argv += agentflags.claude_extra(agent, root, schema)
            except ValueError as e:
                raise UsageError(f"agent: {e}. Nothing was started.") from None
            argv.append(check_prompt(prompt, agent.platform))
            return _assert_allowed(argv, skip=len(argv) - 1, platform=agent.platform), None
        return _assert_allowed([command_path, "--permission-mode", "default", "--settings", settings],
                               platform=agent.platform), None
    if agent.platform == "kiro":
        if mode == RUN:
            argv = [command_path, "chat", "--v3", "--no-interactive", *extra]
            if session is not None and checked_session(agent) is not False:
                argv += list(session.flags)  # one session per helper: --resume on a later start
            if agent.kiro_agent:
                argv += ["--agent", agent.kiro_agent]
            if agent.trust_tools:
                argv.append("--trust-tools=" + ",".join(agent.trust_tools))
            return _assert_allowed(argv, platform=agent.platform), check_prompt(prompt, agent.platform)
        if agent.transport == ACP:
            return _assert_allowed([command_path, "acp", "--agent-engine=v3"], platform=agent.platform), None
        argv = [command_path, "chat", "--v3"]
        if agent.kiro_agent:
            argv += ["--agent", agent.kiro_agent]
        return _assert_allowed(argv, platform=agent.platform), None
    raise UsageError("agent: unknown platform")


# --------------------------------------------- part 2: gate checks (10.R6)


@dataclass
class Check:
    name: str
    ok: bool | None  # None: not run, because an earlier check failed
    detail: str


class BrokerNotStarted(Exception):
    """The enforcement broker of an enforced run could not be started (W78 step 5)."""


@dataclass
class Gate:
    checks: list = field(default_factory=list)
    command_path: str | None = None
    version: tuple | None = None
    plan: str | None = None  # Claude Code: the plan word the login check read (10.R12.4)

    @property
    def gated(self) -> bool:
        return bool(self.checks) and all(c.ok for c in self.checks)

    def reason(self) -> str:
        for c in self.checks:
            if not c.ok:
                return f"{c.name}: {c.detail}"
        return ""


def _run_child(argv: list, stdin: bytes, timeout: float, cwd: str, env: dict | None = None,
               keep_output: bool = True) -> tuple:
    """(exit code or None, stdout bytes). The only place this module starts a short program.

    None means it could not start or did not finish in time (it is then killed). env None: umwayi's
    environment; else exactly env. keep_output False: stdout goes to /dev/null and is never read.
    stderr is never read.
    """
    try:
        proc = subprocess.run(argv, input=stdin, stdout=subprocess.PIPE if keep_output else subprocess.DEVNULL,
                              stderr=subprocess.DEVNULL, timeout=timeout, cwd=cwd, env=env,
                              shell=False, check=False, close_fds=True, pass_fds=())  # F1c: the child inherits no open file
    except subprocess.TimeoutExpired:
        return None, b""
    except (OSError, ValueError):
        return None, b""
    return proc.returncode, (proc.stdout or b"") if keep_output else b""


def parse_version(output: bytes) -> tuple | None:
    m = _VERSION.search(output[:MAX_VERSION_OUTPUT])
    return tuple(int(x) for x in m.groups()) if m else None


def _show(version: tuple) -> str:
    return ".".join(str(x) for x in version)


def python_path() -> str | None:
    """The Python running umwayi, used to run the hook. Must be an absolute path."""
    exe = sys.executable
    return exe if exe and os.path.isabs(exe) else None


def kiro_hook_command(python: str, hook: Path, root: Path) -> str:
    return f"{python} {hook} --root {root}"


def _python_word_ok(word: str) -> bool:
    if word == "python3":
        return True
    return (word.startswith("/") and ".." not in PurePosixPath(word).parts
            and PurePosixPath(word).name.startswith("python"))


def _hook_matches(hook, want_hook: str, want_root: str) -> bool:
    if not isinstance(hook, dict) or hook.get("trigger") != "PreToolUse":
        return False
    if "matcher" in hook and hook["matcher"] != "*":
        return False
    action = hook.get("action")
    if not isinstance(action, dict) or action.get("type") != "command" or not isinstance(action.get("command"), str):
        return False
    words = action["command"].split(" ")
    return (len(words) == 4 and _python_word_ok(words[0]) and words[1] == want_hook
            and words[2] == "--root" and words[3] == want_root)


def find_kiro_hook(workdir: str, root: Path, src: Path | None = None, home: Path | None = None) -> tuple:
    """(path of the matching hook file or None, list of files that were skipped and why). Reads only."""
    want_hook, want_root = str(hook_path("kiro", src)), str(root)
    home = home if home is not None else Path(os.path.expanduser("~"))
    skipped: list = []
    for folder in (Path(workdir) / ".kiro" / "hooks", home / ".kiro" / "hooks"):
        try:
            names = sorted(os.listdir(folder))
        except FileNotFoundError:
            continue
        except OSError:
            skipped.append(f"{folder} cannot be read")
            continue
        for fname in names:
            if not fname.endswith(".json"):
                continue
            p = folder / fname
            try:
                st = os.lstat(p)
            except OSError:
                skipped.append(f"{p} cannot be read")
                continue
            if not stat.S_ISREG(st.st_mode):
                skipped.append(f"{p} is not a regular file")
                continue
            if st.st_size > MAX_HOOK_FILE_BYTES:
                skipped.append(f"{p} is larger than {MAX_HOOK_FILE_BYTES} bytes")
                continue
            try:
                data = json.loads(p.read_bytes().decode("utf-8"))
            except (OSError, UnicodeDecodeError, ValueError, RecursionError):
                skipped.append(f"{p} is not valid JSON")
                continue
            if not isinstance(data, dict) or data.get("version") != "v1" or not isinstance(data.get("hooks"), list):
                continue
            if any(_hook_matches(h, want_hook, want_root) for h in data["hooks"]):
                return p, skipped
    return None, skipped


def _recorder(gate: Gate, order: list):
    def done(name: str, ok: bool, detail: str) -> bool:
        gate.checks.append(Check(name, ok, detail))
        if not ok:
            for rest in order[order.index(name) + 1:]:
                gate.checks.append(Check(rest, None, "an earlier check failed"))
        return ok
    return done


def _sandbox_check(hook: Path, root: Path, done) -> bool:
    """W41 B1: an `enforced` Claude Code start must pass Claude Code's sandbox settings and this machine must be able to host
    them. It reads the settings text umwayi would pass and looks at the machine; it does not start Claude Code, so it does not
    show that the sandbox holds. A refusal names the reason from the fixed list of enforce.REASONS."""
    problem = sandbox_problem(claude_settings(python_path(), hook, root, sandbox=True))
    if problem is None:
        return done("sandbox settings", True, "the fixed sandbox block is in the settings, and this machine can host it "
                                              "(not tested: whether the sandbox holds)")
    return done("sandbox settings", False, f"refused ({problem[0]}): {problem[1]}")


def _hook_checks(platform: str, root: Path, src: Path | None, done, env: dict | None = None) -> bool:
    """The layer 9 hook script and its self-test (10.R6), the same for every platform and transport."""
    hook = hook_path(platform, src)
    try:
        hst = os.lstat(hook)
        hook_ok = stat.S_ISREG(hst.st_mode)
    except OSError:
        hook_ok = False
    if not done("hook script", hook_ok, f"{hook}" + ("" if hook_ok else " is missing or not a regular file")):
        return False
    python = python_path()
    if python is None:
        return done("hook self-test", False, "the path of the Python running umwayi is not known")
    code, _ = _run_child([python, str(hook), "--root", str(root)], SELFTEST_INPUT, SELFTEST_TIMEOUT, str(root),
                         env=env)
    if code != SELFTEST_EXIT:
        what = f"did not answer within {SELFTEST_TIMEOUT:.0f} s or could not start" if code is None else f"exited {code}"
        return done("hook self-test", False,
                    f"the hook {what}; it must block the self-test event with exit {SELFTEST_EXIT}")
    return done("hook self-test", True, f"the hook started and blocked the self-test event (exit {SELFTEST_EXIT})")


def _login_gate(argv: list, cwd: str, env: dict, gate: Gate, done, token_login: bool = False) -> bool:
    """Run `auth status --json` and record the login check. Its output is never printed, logged or kept.
    `token_login` is True only for an agent with `token_env` (G-0059 build 3)."""
    code, out = _run_child(argv, b"", SIGNIN_TIMEOUT, cwd, env=env)
    ok, detail, plan = login_check(code, out[:MAX_LOGIN_OUTPUT + 1], token_login)
    del out
    if ok:
        gate.plan = plan
    return done("login", ok, detail)


def _kiro_login_gate(kiro: str, cwd: str, env: dict, done) -> bool:
    """The Kiro login check (10.R12.13): `kiro-cli whoami` by its exit code only.

    Its output goes to /dev/null and is never read: the field names are not documented and it holds the email.
    """
    code, _ = _run_child(_assert_allowed([kiro, "whoami"]), b"", KIRO_WHOAMI_TIMEOUT, cwd, env=env, keep_output=False)
    if code == 0:
        return done("login", True, "Kiro is signed in (kiro-cli whoami exited 0)")
    if code is None:
        return done("login", False, f"the Kiro sign-in could not be confirmed (kiro-cli whoami gave no answer within "
                                    f"{KIRO_WHOAMI_TIMEOUT:.0f} s). {KIRO_SIGNIN_TEXT}")
    return done("login", False, f"Kiro is not signed in (kiro-cli whoami exited {code}). {KIRO_SIGNIN_TEXT}")


CLAUDE_ACP_ORDER = ["node", "node version", "adapter file", "adapter package", "adapter version",
                    "claude code version", "login", "hook script", "hook self-test"]


def _regular_file(path: Path) -> bool:
    """A regular file, and no link anywhere in the path (the real path is the path itself)."""
    try:
        st = os.lstat(path)
    except OSError:
        return False
    return stat.S_ISREG(st.st_mode) and os.path.realpath(path) == str(path)


def _claude_acp_checks(agent: Agent, root: Path, src: Path | None, gate: Gate, login_only: bool = False) -> Gate:
    """The gate checks of a Claude Code ACP chat, in the order of design.md part 7 (10.R11.6).

    login_only (`umwayi agent login`): the checks up to and with the login check; no hook checks, because the
    sign-in runs no agent and no tool. A failed login check is then what the login is for, not a refusal.
    """
    order = CLAUDE_ACP_ORDER[:CLAUDE_ACP_ORDER.index("login") + 1] if login_only else CLAUDE_ACP_ORDER
    done = _recorder(gate, order)
    env = child_env(os.environ)

    # 1. node on PATH, an absolute path
    node = shutil.which(NODE_COMMAND)
    if not node or not os.path.isabs(node):
        done("node", False, f"{NODE_COMMAND} was not found on PATH (Node.js {NODE_MIN[0]} or later is needed)")
        return gate
    gate.command_path = node
    done("node", True, f"{NODE_COMMAND} found at {node}")

    # 2. node --version: vN.N.N, at least 22
    code, out = _run_child(probe_argv(node, Path(), "node version"), b"", VERSION_TIMEOUT, agent.workdir, env=env)
    m = _NODE_VERSION.fullmatch(out[:MAX_VERSION_OUTPUT]) if code == 0 else None
    version = tuple(int(x) for x in m.groups()) if m else None
    if code is None:
        ok = done("node version", False, f"node --version did not answer within {VERSION_TIMEOUT:.0f} s")
    elif code != 0:
        ok = done("node version", False, f"node --version exited {code}")
    elif version is None:
        ok = done("node version", False, "node --version did not print a version like v22.0.0")
    elif version < NODE_MIN:
        ok = done("node version", False, f"{_show(version)} is older than {_show(NODE_MIN)} "
                                         f"(the adapter needs Node.js {NODE_MIN[0]})")
    else:
        ok = done("node version", True, f"{_show(version)} (at least {_show(NODE_MIN)})")
    if not ok:
        return gate

    # 3. the adapter file, at the fixed path, a regular file and not a link
    adapter = claude_acp_path(CLAUDE_ACP_ADAPTER, src)
    adapter_ok = _regular_file(adapter)
    if not done("adapter file", adapter_ok,
                f"{adapter}" + ("" if adapter_ok else
                                " is missing, a link or not a regular file. Install it yourself: in "
                                f"{CLAUDE_ACP_DIR}/ run npm ci --ignore-scripts (see its README.md)")):
        return gate

    # 4. its package.json: exactly the pinned name and version
    pkg = claude_acp_path(CLAUDE_ACP_PACKAGE_DIR + "/package.json", src)
    data = None
    if _regular_file(pkg):
        try:
            if os.lstat(pkg).st_size <= MAX_FILE_BYTES:
                with open(pkg, "rb") as f:
                    raw = f.read(MAX_FILE_BYTES + 1)
                if len(raw) <= MAX_FILE_BYTES:
                    data = json.loads(raw.decode("utf-8"))
        except (OSError, UnicodeDecodeError, ValueError, RecursionError):
            data = None
    if not isinstance(data, dict):
        done("adapter package", False, f"{pkg} is missing, a link, too big or not valid JSON")
        return gate
    if data.get("name") != CLAUDE_ACP_PACKAGE or data.get("version") != CLAUDE_ACP_VERSION:
        done("adapter package", False, f"the installed package is not {CLAUDE_ACP_PACKAGE} {CLAUDE_ACP_VERSION}; "
                                       f"in {CLAUDE_ACP_DIR}/ run npm ci --ignore-scripts")
        return gate
    done("adapter package", True, f"{CLAUDE_ACP_PACKAGE} {CLAUDE_ACP_VERSION}")

    # 5. NODE ADAPTER --version prints exactly the pin
    code, out = _run_child(probe_argv(node, adapter, "adapter version"), b"", VERSION_TIMEOUT, agent.workdir,
                           env=env)
    if code != 0 or out[:MAX_VERSION_OUTPUT].rstrip(b"\r\n") != CLAUDE_ACP_VERSION.encode("ascii"):
        what = ("did not answer in time or could not start" if code is None else
                f"exited {code}" if code != 0 else f"did not print exactly {CLAUDE_ACP_VERSION}")
        done("adapter version", False, f"the adapter --version {what}")
        return gate
    done("adapter version", True, f"the adapter says {CLAUDE_ACP_VERSION}")

    # 6. NODE ADAPTER --cli --version: the bundled Claude Code, at least 2.1.295
    plat = PLATFORMS["claude-code"]
    code, out = _run_child(probe_argv(node, adapter, "claude code version"), b"", VERSION_TIMEOUT, agent.workdir,
                           env=env)
    version = parse_version(out) if code == 0 else None
    if code is None:
        ok = done("claude code version", False, f"the adapter --cli --version did not answer within "
                                                f"{VERSION_TIMEOUT:.0f} s")
    elif code != 0:
        ok = done("claude code version", False, f"the adapter --cli --version exited {code}")
    elif version is None:
        ok = done("claude code version", False, "no version number in the output of the adapter --cli --version")
    elif version < plat.min_version:
        ok = done("claude code version", False, f"{_show(version)} is older than {_show(plat.min_version)} "
                                                f"({plat.why_version})")
    else:
        gate.version = version
        ok = done("claude code version", True, f"{_show(version)} (at least {_show(plat.min_version)})")
    if not ok:
        return gate

    # 7. the login check (10.R12.3): a Claude subscription must be what pays; only six fields are read
    if not _login_gate(probe_argv(node, adapter, "login"), agent.workdir, env, gate, done,
                       agent.token_env is not None) or login_only:
        return gate

    # 8. the layer 9 Claude Code hook and its self-test, with the same environment
    _hook_checks("claude-code", root, src, done, env=env)
    return gate


def _opencode_shown(name: str) -> str | None:
    """A file name that is safe to show in a refusal: short and plain printable text. None otherwise."""
    return name if len(name) <= 60 and name.isprintable() else None


def _opencode_files(src: Path | None) -> tuple:
    """(ok, detail). The layer 9 generic adapter's hook.py and the plugin's index.js are regular files inside the umwayi
    source tree with no link on the way, and the plugin folder holds index.js and nothing else (OC21): OpenCode
    loads `server` before `index` from a folder without a package.json, so another file there could replace the gate."""
    base = str(src or umwayi_src())
    real_base = os.path.realpath(base)
    files = []
    for rel in (PLATFORMS["opencode"].hook, OPENCODE_PLUGIN_DIR + "/index.js"):
        path = os.path.join(base, *rel.split("/"))
        try:
            st = os.lstat(path)
        except OSError:
            return False, f"{path} is missing or not a regular file"
        if stat.S_ISLNK(st.st_mode):
            return False, f"{path} is a link; it must be a regular file inside the umwayi source tree"
        if not stat.S_ISREG(st.st_mode):
            return False, f"{path} is missing or not a regular file"
        if os.path.realpath(path) != os.path.join(real_base, *rel.split("/")):
            return False, f"{path} is reached through a link or lies outside the umwayi source tree"
        files.append(path)
    folder = os.path.join(base, *OPENCODE_PLUGIN_DIR.split("/"))
    try:
        others = sorted(n for n in os.listdir(folder) if n != "index.js")
    except OSError:
        return False, f"{folder} cannot be listed"
    if others:
        shown = [n for n in others if _opencode_shown(n)][:OPENCODE_MAX_SHOWN_NAMES]
        hidden = len(others) - len(shown)
        more = f" and {hidden} other name(s)" if hidden else ""
        return False, f"{folder} holds more than index.js: {', '.join(shown)}{more}"
    return True, f"{files[0]} and {files[1]} are regular files inside {base}, and the plugin folder holds index.js only"


def _opencode_managed() -> str | None:
    """None, or the managed OpenCode place that exists (OC4). A managed config outranks the one umwayi passes."""
    found = None
    for path in OPENCODE_MANAGED_DIRS:
        if os.path.lexists(path):
            found = path
            break
    if found is None:
        candidates = [os.path.join(OPENCODE_MANAGED_PLIST_ROOT, OPENCODE_MANAGED_PLIST)]
        try:
            with os.scandir(OPENCODE_MANAGED_PLIST_ROOT) as it:
                for n, entry in enumerate(it):
                    if n >= 1000:
                        break
                    if entry.is_dir(follow_symlinks=False):
                        candidates.append(os.path.join(entry.path, OPENCODE_MANAGED_PLIST))
        except OSError:
            pass
        found = next((c for c in candidates if os.path.lexists(c)), None)
    if found is None:
        return None
    return f"{found} exists; a managed OpenCode configuration outranks the one umwayi passes"


def _opencode_other_config(workdir: str, home: str) -> str | None:
    """None, or why another OpenCode config could widen the gate (OC7). A text match on names and quoted words, never a
    parse; only names, sizes and the fixed words are ever shown, never the text of a file."""
    seen = set()
    for start in (workdir, os.path.realpath(workdir)):  # the path as given, then the real one
        folder = start
        while True:
            if folder not in seen:
                seen.add(folder)
                for name in OPENCODE_PROJECT_NAMES:
                    path = os.path.join(folder, name)
                    if os.path.lexists(path):
                        return f"{path} exists in the workdir or a folder above it"
            parent = os.path.dirname(folder)
            if parent == folder:
                break
            folder = parent
    path = os.path.join(home, ".opencode")
    if os.path.lexists(path):
        return f"{path} exists in the home folder"
    xdg = os.environ.get("XDG_CONFIG_HOME")
    folder = os.path.join(xdg if xdg and os.path.isabs(xdg) else os.path.join(home, ".config"), "opencode")
    for name in OPENCODE_GLOBAL_ENTRIES:
        path = os.path.join(folder, name)
        if os.path.lexists(path):
            return f"{path} exists in the global OpenCode folder"
    for name in OPENCODE_GLOBAL_FILES:
        path = os.path.join(folder, name)
        try:
            st = os.lstat(path)
        except FileNotFoundError:
            continue
        except OSError:
            return f"{path} cannot be read"
        if not stat.S_ISREG(st.st_mode):
            return f"{path} is a link or not a regular file"
        if st.st_size > OPENCODE_MAX_GLOBAL_CONFIG:
            return f"{path} is larger than {OPENCODE_MAX_GLOBAL_CONFIG} bytes"
        try:
            with open(path, "rb") as f:
                text = f.read(OPENCODE_MAX_GLOBAL_CONFIG + 1).decode("utf-8")
        except (OSError, UnicodeDecodeError):
            return f"{path} cannot be read as UTF-8 text"
        if len(text.encode("utf-8")) > OPENCODE_MAX_GLOBAL_CONFIG:
            return f"{path} is larger than {OPENCODE_MAX_GLOBAL_CONFIG} bytes"
        for key in OPENCODE_GLOBAL_KEYS:
            if f'"{key}"' in text:
                return f'{path} holds the key "{key}"'
    return None


def muse_env(environ) -> dict:
    """The environment of a Muse start: `environ` minus every Muse and Meta variable whose name says it holds a key, a token or a secret. `environ` is not
    changed and no value is read into a line; the removed NAMES are what `agent check` shows. The names of OTHER_CREDENTIAL_ENV are dropped too."""
    return {k: v for k, v in muse.child_env(environ)[0].items() if k not in OTHER_CREDENTIAL_ENV}


def muse_gate_command(root, src: Path | None = None) -> str:
    """The command the `.muse/hooks.json` of a Muse run must call: the generic adapter of layer 9, with the umwayi root. An assumption until the real
    check (M3) shows what Muse's hook sends and expects."""
    return f"{python_path()} {hook_path('muse', src)} --root {os.path.realpath(str(root))}"


def _muse_version_line(code, out, plat: Platform, command: str) -> tuple:
    """(ok, detail, version) of `muse --version`: no answer in time, a failing exit, or an answer. No minimum is pinned, and the sign-in is not checked
    (no command for it is known yet, M3), and the line says so. Written apart from the OpenCode checks on purpose: their mutation tests need
    their own lines to stay unique in this file."""
    flag = plat.version_flag
    if code is None:
        return False, f"{command} {flag} did not answer within {MUSE_VERSION_TIMEOUT:.0f} s", None
    if code:
        return False, f"{command} {flag} exited {code}", None
    version = parse_version(out)
    shown = f"{_show(version)} (no minimum is pinned)" if version else "answered (no version number found; no minimum is pinned)"
    return True, shown + "; the sign-in is not checked: no command for it is known yet", version


def _muse_checks(agent: Agent, plat: Platform, gate: Gate, root: Path, src: Path | None) -> Gate:
    """The checks of a Muse agent, in order, the first failure ends it: command, version, hook file, key variables. Reads only; starts no model.
    `muse --version` runs in the workdir with the allow-listed environment of `enforced_env`, so no key variable reaches it."""
    done = _recorder(gate, ["command", "version", "hook file", "key variables"])
    found = shutil.which(agent.command)
    if not (found and os.path.isabs(found)):
        done("command", False, f"{agent.command} was not found on PATH")
        return gate
    gate.command_path = found
    done("command", True, f"{agent.command} found at {found}")
    _, removed = muse.child_env(os.environ)  # the key variables a start would remove (names only)
    code, out = _run_child([found, plat.version_flag], b"", MUSE_VERSION_TIMEOUT, agent.workdir, env=enforced_env(os.environ, agent))
    version_ok, detail, gate.version = _muse_version_line(code, out, plat, agent.command)
    if not done("version", version_ok, detail):
        return gate
    # G-0256: no hook file is asked for. Muse loads no project hook in a folder it does not trust, so the file proved
    # nothing; every Muse run is started read only instead (muse.READ_ONLY_FLAGS), with no tool that needs the gate.
    if getattr(agent, "writes", False) is True:  # the owner, 2026-12-12: a Muse agent that builds. The hook file is written by umwayi at each start.
        hook = hook_path("muse", src)
        if not done("hook file", _regular_file(hook), f"umwayi writes .muse/hooks.json into the run folder at each start; it calls {hook}"
                    if _regular_file(hook) else f"the gate hook {hook} is missing, a link or not a regular file"):
            return gate
    else:
        done("hook file", True, "not needed: Muse is started read only (" + " ".join(muse.READ_ONLY_FLAGS)
             + "), so it has no tool the gate would have to see")
    done("key variables", True, ("removed from the child, names only: " + ", ".join(removed)) if removed else "none set")
    return gate


ROUTE_VERSION_TIMEOUT = 15.0  # seconds for `NAME --version` of a route CLI
ROUTE_COOPERATIVE = ("cooperative: no hook runs inside this CLI; a reader is started with the CLI's own words that deny tools, "
                     "and only an agent row with writes: true gets the write words")


def _route_checks(agent: Agent, plat: Platform, gate: Gate) -> Gate:
    """G-0387: the checks of a route platform agent, in order, the first failure ends it: built, command, version, sign in,
    enforcement. Reads only; starts no model. `NAME --version` runs in the workdir with the allow-listed environment of
    `enforced_env`. The sign in line comes from `umwayi/signincheck.py` (a status command it knows is run by the container, not here):
    a CLI with no read only status command says so, and the first run shows it. Enforcement is always cooperative."""
    done = _recorder(gate, ["built", "command", "version", "sign in", "enforcement"])
    if not done("built", routeplatform.is_startable(agent.platform), routeplatform.check_detail(agent.platform)):
        return gate
    found = shutil.which(agent.command)
    if not (found and os.path.isabs(found)):
        done("command", False, f"{agent.command} was not found on PATH")
        return gate
    gate.command_path = found
    done("command", True, f"{agent.command} found at {found}")
    code, out = _run_child([found, plat.version_flag], b"", ROUTE_VERSION_TIMEOUT, agent.workdir, env=enforced_env(os.environ, agent))
    version = parse_version(out) if code == 0 else None
    if code is None:
        ok = done("version", False, f"{agent.command} {plat.version_flag} did not answer within {ROUTE_VERSION_TIMEOUT:.0f} s")
    elif code != 0:
        ok = done("version", False, f"{agent.command} {plat.version_flag} exited {code}")
    elif version is None:
        ok = done("version", False, f"no version number in the output of {agent.command} {plat.version_flag}")
    else:
        gate.version = version
        ok = done("version", True, f"{_show(version)} (no minimum is pinned)")
    if not ok:
        return gate
    from umwayi import signincheck  # late: a pure module, read only here
    if agent.platform == "bedrock-aider":  # G-0560: the Aider route has no login of its own: it needs the credential proxy of the launcher
        found_proxy = proxyaccess.found(os.environ) is not None
        if not done("sign in", found_proxy, "credential proxy found (names only)" if found_proxy else proxyaccess.NO_PROXY_LINE):
            return gate
    elif agent.platform in BEDROCK_PLATFORMS:  # G-0557: the Aider route too. G-0548: no AWS login file means the route is off (names of files only, no file is opened)
        found_login = routeplatform.aws_login_found(os.environ.get("HOME") or os.path.expanduser("~"))
        if not done("sign in", found_login, "AWS login files found under .aws (names only, never opened)" if found_login
                    else routeplatform.BEDROCK_NO_LOGIN_LINE):
            return gate
    else:
        done("sign in", True, "no read only status command for this CLI: the first run shows it" if agent.platform in signincheck.NO_COMMAND
             else "not checked here: the container runs its status command and prints the Sign-in check line")
    done("enforcement", True, ROUTE_COOPERATIVE)
    return gate


def _opencode_checks(agent: Agent, plat: Platform, gate: Gate, src: Path | None, home: Path | None) -> Gate:
    """The six checks of an OpenCode agent (10.R13.8), in order, the first failure ends it: command, version, files,
    managed config, other config, route. Reads only. `opencode --version` runs in the workdir with the allow-listed
    environment and an empty inline config (the version flag starts no server)."""
    order = ["command", "version", "files", "managed config", "other config", "route"]
    done = _recorder(gate, order)
    found = shutil.which(agent.command)
    if not found or not os.path.isabs(found):
        done("command", False, f"{agent.command} was not found on PATH")
        return gate
    gate.command_path = found
    done("command", True, f"{agent.command} found at {found}")

    code, out = _run_child([found, plat.version_flag], b"", OPENCODE_VERSION_TIMEOUT, agent.workdir,
                           env=opencode_env(os.environ, "{}"))
    version = parse_version(out) if code == 0 else None
    if code is None:
        ok = done("version", False, f"{agent.command} {plat.version_flag} did not answer within "
                                    f"{OPENCODE_VERSION_TIMEOUT:.0f} s")
    elif code != 0:
        ok = done("version", False, f"{agent.command} {plat.version_flag} exited {code}")
    elif version is None:
        ok = done("version", False, f"no version number in the output of {agent.command} {plat.version_flag}")
    elif version < plat.min_version:
        ok = done("version", False, f"{_show(version)} is older than {_show(plat.min_version)} ({plat.why_version})")
    else:
        gate.version = version
        ok = done("version", True, f"{_show(version)} (at least {_show(plat.min_version)})")
    if not ok:
        return gate

    files_ok, detail = _opencode_files(src)
    if not done("files", files_ok, detail):
        return gate

    managed = _opencode_managed()
    if not done("managed config", managed is None, managed or "no managed OpenCode configuration found"):
        return gate

    home_text = str(home) if home else os.path.expanduser("~")
    other = _opencode_other_config(agent.workdir, home_text)
    if not done("other config", other is None, other or "no other OpenCode configuration found that can widen the gate"):
        return gate

    try:
        integration, _ = opencode_route(agent.provider)
    except OpenCodeRefused as e:
        done("route", False, str(e).removeprefix("agent: ").removesuffix(" Nothing was started."))
        return gate
    done("route", True, f"provider {agent.provider} (integration.use allows {integration})")
    return gate


def gate_checks(agent: Agent, root, src: Path | None = None, home: Path | None = None,
                mode: str | None = None) -> Gate:
    """Every check from 10.R6.1 (or 10.R11.6 for a Claude Code ACP chat), in order.

    The first that fails ends it; the rest are 'not run'. mode RUN for a Claude Code agent with
    transport acp: the checks of `claude -p`, because `agent run` stays headless `claude -p`.
    """
    root = _root(root)
    plat = PLATFORMS[agent.platform]
    gate = Gate()
    if mode == LOGIN and not can_login(agent):
        raise UsageError(LOGIN_ONLY)
    if (agent.platform == "claude-code" and mode != LOGIN and is_claude_acp(agent, mode)
            and scrub_applies(root, agent.name, _dt.date.today().isoformat())):
        # W41 B1: the ACP adapter takes no --settings, so no sandbox block can reach it. Refused, never a fallback.
        gate.checks.append(Check("sandbox settings", False, "refused (profile): the Claude Code ACP adapter takes no sandbox "
                                 "settings; use transport cli for this agent, or set it cooperative at your terminal"))
        return gate
    if routeplatform.is_route_platform(agent.platform):  # G-0387: a route CLI as a platform
        return _route_checks(agent, plat, gate)
    if agent.platform == "muse":  # M2 part 2, step 1: the checks, and no start
        return _muse_checks(agent, plat, gate, root, src)
    if agent.platform == "opencode":  # the six checks of 10.R13.8
        return _opencode_checks(agent, plat, gate, src, home)
    if is_claude_acp(agent, mode):
        return _claude_acp_checks(agent, root, src, gate, login_only=mode == LOGIN)
    claude = agent.platform == "claude-code"
    kiro = agent.platform == "kiro"
    sandboxed = claude and mode != LOGIN and scrub_applies(root, agent.name, _dt.date.today().isoformat())
    order = ["command", "version", "login"] + ([] if mode == LOGIN else
                                               ["hook script", "hook self-test"] + (["kiro hook file"] if kiro else [])
                                               + (["sandbox settings"] if sandboxed else []))
    done = _recorder(gate, order)
    # the environment the agent itself will get: the allow list when it is enforced (W78 step 2), else without the
    # credential names (10.R12.6, 10.R12.13)
    env, token_seat, coop_token = gate_env(root, agent, mode, claude)

    found = shutil.which(agent.command)
    if not found or not os.path.isabs(found):
        done("command", False, f"{agent.command} was not found on PATH")
        return gate
    gate.command_path = found
    done("command", True, f"{agent.command} found at {found}")

    code, out = _run_child([found, plat.version_flag], b"", VERSION_TIMEOUT, agent.workdir, env=env)
    version = parse_version(out) if code == 0 else None
    if code is None:
        ok = done("version", False, f"{agent.command} {plat.version_flag} did not answer within {VERSION_TIMEOUT:.0f} s")
    elif code != 0:
        ok = done("version", False, f"{agent.command} {plat.version_flag} exited {code}")
    elif version is None:
        ok = done("version", False, f"no version number in the output of {agent.command} {plat.version_flag}")
    elif version < plat.min_version:
        ok = done("version", False, f"{_show(version)} is older than {_show(plat.min_version)} ({plat.why_version})")
    else:
        gate.version = version
        ok = done("version", True, f"{_show(version)} (at least {_show(plat.min_version)})")
    if not ok:
        return gate

    if (token_seat or cooperative_token_wanted(agent, os.environ)) and mode != LOGIN and agent.token_env not in env:  # G-0059 build 4, G-0402: the token is not set
        done("login", False, TOKEN_UNSET)
        return gate
    if claude and not _login_gate(_assert_allowed([found, "auth", "status", "--json"]), agent.workdir, env, gate,
                                  done, agent.token_env is not None):
        return gate
    if coop_token and gate.checks and gate.checks[-1].name == "login" and gate.checks[-1].ok:  # G-0402: the name of the agent, never a value
        gate.checks[-1].detail += "; " + cooperative_line(agent.name)
    if kiro and not _kiro_login_gate(found, agent.workdir, env, done):
        return gate
    if mode == LOGIN:
        return gate

    if not _hook_checks(agent.platform, root, src, done):
        return gate
    hook = hook_path(agent.platform, src)
    if sandboxed and not _sandbox_check(hook, root, done):
        return gate

    if agent.platform == "kiro":
        want = kiro_hook_command("python3", hook, root)
        if " " in str(hook) or " " in str(root):
            done("kiro hook file", False, "the hook path or the root has a space, and a Kiro command hook runs "
                                          "in a shell; move umwayi-os or the root to a path without spaces")
            return gate
        path, skipped = find_kiro_hook(agent.workdir, root, src, home)
        note = f" (skipped: {'; '.join(skipped)})" if skipped else ""
        if path is None:
            done("kiro hook file", False,
                 f"no PreToolUse hook for every tool runs exactly '{want}' in {agent.workdir}/.kiro/hooks/ or "
                 f"~/.kiro/hooks/. Add the hook file from adapters/kiro/README.md yourself. The root must be "
                 f"written as its resolved path, {root} (pwd -P in the root prints it; on macOS /var is "
                 f"/private/var){note}")
            return gate
        done("kiro hook file", True, f"{path}{note}")
    return gate


def with_workdir(root, agent: Agent, workdir) -> Agent:
    """W9.6b: `--workdir PATH` for `agent run` and `agent check`. None: the agent as it is, so nothing changes. Otherwise
    the path must be a worktree that umwayi made (goalgit.verify_tree: the exact path under the fixed worktree root, a
    real folder, the toplevel is itself, the common dir is the root repo's) and must pass the working folder rule of
    agents.yaml. It then replaces the agent's `workdir`, so the gate checks and the start use that folder. Anything else
    is a usage error (64) with a fixed sentence that does not echo the path, before anything is read or started."""
    if workdir is None:
        return agent
    from umwayi import goalgit  # only when the option is used
    path = goalgit.verify_tree(root, workdir)
    if _workdir_problem(path, _real(str(root))) is not None:
        raise goalgit.PathRefused("path")
    return replace(agent, workdir=path)


def gate_env(root, agent, mode, claude=None) -> tuple:
    """(env, token_seat, coop_token): the environment the gate check of `agent` runs its status command in, built in one place so the sign in probe of a slice
    (`gate_login_refused`) and the real gate see the same variables (N52, e2e58: the probe was given the token and said signed in, the gate was not and said
    not signed in)."""
    claude = agent.platform == "claude-code" if claude is None else claude
    token_seat = False
    if scrub_applies(root, agent.name, _dt.date.today().isoformat()):
        env = enforced_env(os.environ, agent)
        token_seat = claude and mode != LOGIN and token_wanted(agent, seatbelt_start_here())  # G-0059 build 4
        env.update(token_pass(os.environ, agent, token_seat))
    else:
        env = claude_env(os.environ) if claude else kiro_env(os.environ)
    coop_token = {}
    if claude and mode != LOGIN and not token_seat:  # G-0402: a cooperative Modal container passes the token by name; the Seatbelt rule is unchanged
        coop_token = cooperative_token_pass(os.environ, agent)
        env.update(coop_token)
    return env, token_seat, coop_token


def gate_login_refused(root) -> tuple:
    """N52 (e2e58: `helper claude: signed in` at the probe, `login: not signed in` at the gate of the planning run and of the judge u-guide): the names of the
    Claude Code agents (transport cli) of `root` whose gate login check says not signed in, and how many were checked. It runs the same `auth status --json` in the
    same environment as the gate (`gate_env`), once for each distinct (token_env, confine, command) row shape, and reads the exit code and the five named keys
    only (`login_check`). A start that cannot be made or an answer that is not clear checks nothing and refuses nothing. Returns (names, checked)."""
    refused, checked, seen = [], 0, {}
    try:
        for agent in load(root):
            if agent.platform != "claude-code" or agent.transport == ACP:
                continue
            shape = (agent.token_env, bool(agent.confine), agent.command)
            if shape not in seen:
                seen[shape] = None
                found = shutil.which(agent.command)
                if not found or not os.path.isabs(found):
                    continue
                env, token_seat, _coop = gate_env(root, agent, RUN, True)
                if (token_seat or cooperative_token_wanted(agent, os.environ)) and agent.token_env not in env:
                    seen[shape] = False  # the gate says TOKEN_UNSET: not signed in too
                else:
                    code, out = _run_child(_assert_allowed([found, "auth", "status", "--json"]), b"", SIGNIN_TIMEOUT, agent.workdir, env=env)
                    ok, detail, _plan = login_check(code, out[:MAX_LOGIN_OUTPUT + 1], agent.token_env is not None)
                    del out
                    seen[shape] = True if ok else (False if detail.startswith("not signed in") else None)  # only a clear answer counts
            if seen[shape] is None:
                continue
            checked += 1
            if seen[shape] is False:
                refused.append(agent.name)
    except Exception:  # noqa: BLE001  a probe never stops a slice
        return [], 0
    return refused, checked


def lacks_token_env(agent, environ=None) -> bool:
    """N54: True when `agent` is a Claude Code row with no `token_env` while the token variable is set in `environ` (the parent environment): the gate then runs
    `auth status` without the token, which is why the probe passes and the gate refuses. Pure."""
    env = os.environ if environ is None else environ
    return (getattr(agent, "platform", None) == "claude-code" and getattr(agent, "token_env", None) is None
            and bool(env.get("CLAUDE_CODE_OAUTH_TOKEN")))


def check_agent(root, name: str, given: str | None = None, home: Path | None = None,
                workdir: str | None = None) -> Result:
    """`umwayi agent check NAME`: every gate check, one line each. Starts no agent and writes nothing.

    0: the agent can be gated. 2: it cannot. 64: a usage or config error. workdir (W9.6b) is a worktree umwayi made: the
    checks are then those of that folder.
    """
    root = _root(root)
    agent = with_workdir(root, find(load(root, given), name), workdir)
    gate = gate_checks(agent, root, home=home)
    lines = [f"Agent {agent.name}: {agent.platform}, transport {agent.transport}, workdir {agent.workdir}"]
    if is_claude_acp(agent, CHAT):
        lines.append("These are the checks of a Claude Code ACP chat (node and the pinned adapter "
                     f"{CLAUDE_ACP_PACKAGE} {CLAUDE_ACP_VERSION}); 'umwayi agent run' for this agent "
                     "starts claude -p and runs the checks of transport cli.")
    st = kill.state(root)
    lines.append(f"kill switch: {st}" + ("" if st == kill.OFF else " (a start would stop now with exit 3)"))
    for c in gate.checks:
        mark = "ok" if c.ok else ("no" if c.ok is False else "not run")
        lines.append(f"{mark}: {c.name}: {c.detail}")
    if not gate.gated:
        lines.append(f"Not gated: agent {agent.name} would be refused (exit 2). Nothing was started.")
        return Result(2, lines)
    if agent.platform == "muse":
        argv, _ = build_argv(agent, RUN, gate.command_path, root, python_path(), prompt="PROMPT")
        lines.append(f"run would start: {json.dumps(argv)} with the environment minus the Muse and Meta key variables")
        lines.append(f"Gated: the checks of Muse agent {agent.name} passed. {MUSE_NO_CHAT.removeprefix('agent: ')}")
        return Result(0, lines)
    if routeplatform.is_route_platform(agent.platform):  # G-0387: a route CLI takes a run only, never a chat; say what a run would start
        if not routeplatform.is_startable(agent.platform):
            lines.append(f"Not gated: {routeplatform.refusal(agent.platform)}. Nothing was started.")
            return Result(2, lines)
        argv, _ = build_argv(agent, RUN, gate.command_path, root, python_path(), prompt="PROMPT")
        lines.append(f"run would start: {json.dumps(argv)} with the allow-listed environment; no hook runs inside this CLI (cooperative)")
        lines.append(f"Gated: the checks of {agent.platform} agent {agent.name} passed. Nothing was started.")
        return Result(0, lines)
    if agent.platform == "opencode":  # the six checks of 10.R13.8; the chat itself is 10.R13.10 to 10.R13.12
        argv, _ = build_argv(agent, CHAT, gate.command_path, root, python_path())
        lines.append(f"chat would start: {json.dumps(argv)} with the allow-listed environment and the inline config; "
                     "the chat goes on only after the plugin has written the canary in the session")
        lines.append(f"Gated: the checks for an OpenCode chat of agent {agent.name} passed. Nothing was started.")
        return Result(0, lines)
    python = python_path()
    if is_claude_acp(agent, CHAT):
        argv, _ = build_argv(agent, CHAT, gate.command_path, root, python)
        lines.append(f"chat would start: {json.dumps(argv)} with the allow-listed environment; the chat goes on only "
                     "after the SessionStart canary has run in the session")
        lines.append(f"Gated: the checks for a Claude Code ACP chat of agent {agent.name} passed. Nothing was started.")
        return Result(0, lines)
    modes = [RUN, CHAT]
    for mode in modes:
        argv, stdin = build_argv(agent, mode, gate.command_path, root, python,
                                 prompt="PROMPT" if mode == RUN else None,
                                 sandbox=agent.platform == "claude-code" and scrub_applies(root, agent.name,
                                                                                          _dt.date.today().isoformat()))
        shown = json.dumps(argv)
        lines.append(f"{mode} would start: {shown}" + (" with the prompt on stdin" if stdin is not None else ""))
    lines.append(f"Gated: agent {agent.name} can be started. Nothing was started.")
    return Result(0, lines)


# --------------------------------------------- part 3: `umwayi agent run` (10.R3, 10.R4, 10.R8)

SOURCE = "umwayi agent run"
SECONDS_PER_MINUTE = 60
SAME_BODY_REFUSALS = 2  # G-0714c: the run of an Aider builder ends when the proxy refused the same body this many times
SAME_BODY_LINE = "Bedrock proxy: the body is over the limit of the model: the same %d bytes were refused again (limit %d bytes, %d times); a body that was refused is not sent again"
WATCH_INTERVAL = 1.0  # seconds between kill switch, logbook and timeout checks while an agent runs
STOP_GRACE = 10.0  # seconds between SIGTERM and SIGKILL
TELEMETRY_GRACE = 6.0  # seconds, at most, for a report still being received after the agent was stopped (B.R2)
ASK_RECOMMENDATION = ("Keep it stopped unless you trust this agent for this kind of task. To allow it, add a Yes "
                      "rule for action type agent_run with this agent in rules.yaml. Answering this item does not "
                      "start the agent.")
NOT_LOGGED = "The prompt and the conversation are not written to the logbook."
BUDGET_ASK_RECOMMENDATION = ("Keep it stopped unless this spend is fine. To allow it, add a Yes rule for budget_check "
                             "to rules.yaml; answering this item does not start the agent.")
LOGIN_NOT_LOGGED = "What the login printed was not read and is not written to the logbook."


def read_prompt(prompt: str | None, prompt_file: str | None, from_stdin: bool, stdin) -> str:
    """The prompt, given in exactly one way. Anything else is a usage error (exit 64). Never logged."""
    ways = (prompt is not None) + (prompt_file is not None) + bool(from_stdin)
    if ways != 1:
        raise UsageError("agent: give the prompt in exactly one way: --prompt TEXT, --prompt-file PATH, "
                         "or - to read it from stdin")
    if prompt is not None:
        return prompt
    if prompt_file is not None:
        try:
            st = os.lstat(prompt_file)
        except OSError:
            raise UsageError("agent: the prompt file was not found or cannot be read") from None
        if not stat.S_ISREG(st.st_mode):
            raise UsageError("agent: the prompt file must be a regular file, not a link or a folder")
        if st.st_size > MAX_PROMPT_BYTES:
            raise UsageError(f"agent: the prompt is larger than {MAX_PROMPT_BYTES} bytes")
        try:
            with open(prompt_file, "rb") as f:
                data = f.read(MAX_PROMPT_BYTES + 1)
        except OSError:
            raise UsageError("agent: the prompt file cannot be read") from None
    else:
        try:
            data = stdin.read(MAX_PROMPT_BYTES + 1)
        except Exception:
            raise UsageError("agent: the prompt could not be read from stdin") from None
    if len(data) > MAX_PROMPT_BYTES:
        raise UsageError(f"agent: the prompt is larger than {MAX_PROMPT_BYTES} bytes")
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        raise UsageError("agent: the prompt is not valid UTF-8") from None


def _one_line(text: str, limit: int = 300) -> str:
    """Safe for one logbook field: printable, one line, no spaces at the ends."""
    text = "".join(ch if ch.isprintable() else "?" for ch in str(text)).strip()
    return (text[: limit - 3] + "...") if len(text) > limit else (text or "-")


def _exit_text(code: int) -> str:
    return f"by signal {-code}" if code < 0 else f"with code {code}"


QUEUE_SUMMARY_ROWS = 5  # open queue items listed by name before a chat starts


def _proc_stat(pid) -> tuple | None:
    """(state, parent pid, start time) from /proc/PID/stat, or None if it cannot be read (Linux only)."""
    try:
        with open(f"/proc/{pid}/stat", "rb") as f:
            rest = f.read().rsplit(b")", 1)[1].split()
        return rest[0].decode("ascii", "replace"), int(rest[1]), int(rest[19])
    except (OSError, IndexError, ValueError):
        return None


def _descendants(root_pid: int) -> dict:
    """pid -> start time of every live, non-zombie descendant of root_pid, from one pass over /proc."""
    children: dict = {}
    try:
        names = os.listdir("/proc")
    except OSError:
        return {}
    for name in names:
        if not name.isdigit():
            continue
        st = _proc_stat(name)
        if st is not None and st[0] != "Z":
            children.setdefault(st[1], []).append((int(name), st[2]))
    found, todo = {}, [root_pid]
    while todo:
        for pid, start in children.get(todo.pop(), []):
            if pid not in found:
                found[pid] = start
                todo.append(pid)
    return found


def _same_process(pid: int, start: int) -> bool:
    """True if pid is still the process seen before (same start time, not a zombie): a reused pid is never signalled."""
    st = _proc_stat(pid)
    return st is not None and st[0] != "Z" and st[2] == start


def _signal_pid(pid: int, sig: int) -> None:
    try:
        os.kill(pid, sig)
    except (ProcessLookupError, PermissionError):
        pass


def _feed(pipe, data: bytes) -> None:
    """Write the prompt to the agent's stdin and close it, so the agent sees the end of the instruction."""
    try:
        pipe.write(data)
    except (OSError, ValueError):
        pass  # the agent closed its stdin or was stopped: its exit is logged
    finally:
        try:
            pipe.close()
        except (OSError, ValueError):
            pass


class _Signalled(BaseException):
    """umwayi itself got SIGTERM or SIGHUP. A BaseException, so no `except Exception` swallows it."""

    def __init__(self, signum: int):
        super().__init__(signum)
        self.signum = signum


class _Run:
    """One `umwayi agent run`, `umwayi agent chat` or `umwayi agent login`. go() returns a Result; the agent (or
    the sign-in) is stopped on every path out.

    run:  the agent gets /dev/null or the prompt on stdin, in its own session and process group, and is
          stopped by signalling that group.
    chat: the agent gets the owner's terminal unchanged (stdin, stdout and stderr inherited) and stays in
          umwayi's process group, because an interactive screen needs the controlling terminal. It is
          stopped by signalling its pid and every descendant umwayi has seen (read from /proc once a
          second), never umwayi's own group. While it runs, Ctrl-C is caught by a no-op handler in umwayi,
          so it reaches the agent only; the old handler is put back on every path.
    login: the sign-in (10.R12.9) gets the owner's terminal like a cli chat and is stopped the same way. umwayi
          has no pipe to it, so it never sees what it prints; afterwards the login check decides.
    """

    def __init__(self, root: Path, agent: Agent, prompt: str | None, clock, mode: str = RUN, out=None,
                 options: RunOptions | None = None, worktree: str | None = None, scope_file: str | None = None,
                 task_id: str | None = None, session=None):
        self.session = session  # the helper's session (umwayi/helpersession.py), or None
        self.scope_file = scope_file  # W9.16: a scope file of a goal task; the Claude Code hook passes it to `umwayi check --scope`
        self.task_id = task_id  # try 7: the goal task of the run; with `session: true` the argv carries its stable id
        self.options = options or RunOptions()  # W9.6: all None unless `agent run` was given an option
        self.worktree = worktree  # W9.6b: the name of the worktree given by --workdir, None when the option is not used
        self.root = root
        self.agent = agent
        self.prompt = prompt
        self.clock = clock  # today's date, asked again for every entry (a run can pass midnight)
        self.mode = mode
        self.out = out  # chat: where the queue summary goes before the agent starts
        self.proc = None
        self.started = None
        self.fast_end = None  # Q-1278: (exit code, seconds) of a helper that ended on its own
        self.signalled = False
        self.seen = {}  # chat: pid -> start time of every descendant of the agent seen so far
        self.tty = None  # chat: (fd, termios attributes) to put back after the agent
        self.canary = None  # Claude Code ACP chat: (private folder, token) of this start
        self.meta = None  # Claude Code ACP chat: the _meta of session/new
        self.opencode_config = None  # OpenCode chat: the inline config, passed in OPENCODE_CONFIG_CONTENT
        self.gate = None  # login: the gate of the checks before the sign-in (the program found, for the check after)
        self.budget = None  # budget governor: the reservation of this start (run id, micros, units, receiver)
        self.model_gone_name = None  # try 7, Opt-2: the gone model when a Muse run ends with the model_gone refusal, else None
        self.model_used_up = False  # G-0449: a Muse run that ends with the usage credits used up; the ACP end sets it for OpenCode
        self.muse_output = bytearray()  # a Muse run: the first bytes of its standard output, for the model_gone scan
        self._muse_thread = None  # a Muse run: the thread that drains its standard output to the terminal
        self._err_spool = None  # G-0430: a route run: its error stream goes to a temporary file, is read back, then written to the same place

    # ------------------------------------------------------------ logbook

    def log(self, added: str, checked: str, not_done: str) -> str | None:
        """One entry through the checked append. Returns None, or why it could not be written."""
        mark = logbook.supervised_mark(logbook.supervised_run(self.root))
        try:
            logbook.append(self.root, logbook.Entry(self.clock(), SOURCE, _one_line(added), _one_line(checked) + mark,
                                                    _one_line(not_done)))
        except UmwayiError as e:
            return str(e).rstrip(". ")
        return None

    END_LOG_TRIES, END_LOG_WAIT_S = 3, (1.0, 2.0)  # G-0686d (R2-14)

    def log_end(self, added: str, checked: str, not_done: str) -> str | None:
        """G-0686d (R2-14, e2e 34: a judge that exited 0 was lost because another command held the logbook lock): the end record of a run is
        written again after a short wait while the logbook lock is busy (as a client retries a busy lock with a growing wait). Any other
        reason is returned at once, as `log` does."""
        why = self.log(added, checked, not_done)
        for wait in self.END_LOG_WAIT_S[:self.END_LOG_TRIES - 1]:
            if why is None or "holds the logbook lock" not in why:
                break
            time.sleep(wait)
            why = self.log(added, checked, not_done)
        return why

    @staticmethod
    def result(code: int, lines: list, why: str | None = None) -> Result:
        if why is not None:
            lines = lines + [f"The logbook could not be written ({why}). Nothing was logged."]
        return Result(code, lines)

    # ------------------------------------------------------------ signals

    _old_sigint = None

    @staticmethod
    def _sigint_while_chatting(_signum, _frame):
        """Ctrl-C goes to the whole foreground group: the agent handles it, umwayi does nothing.

        A Python handler, not SIG_IGN: an ignored signal stays ignored in the child after exec, so
        SIG_IGN would also stop the agent from seeing Ctrl-C.
        """

    def _save_terminal(self) -> None:
        try:
            import termios
            if os.isatty(0):
                self.tty = (0, termios.tcgetattr(0))
        except Exception:
            self.tty = None

    def _restore_terminal(self) -> None:
        """An interactive agent stopped by a signal can leave the terminal in raw mode; put back what it was."""
        if self.tty is None:
            return
        try:
            import termios
            termios.tcsetattr(self.tty[0], termios.TCSADRAIN, self.tty[1])
        except Exception:
            pass
        self.tty = None

    def _on_signal(self, signum, _frame):
        if self.signalled:
            return  # stopping already; a second signal must not interrupt the stop
        self.signalled = True
        raise _Signalled(signum)

    def go(self) -> Result:
        previous = {}
        for sig in (signal.SIGTERM, signal.SIGHUP):
            previous[sig] = signal.signal(sig, self._on_signal)
        try:
            with ExitStack() as stack:
                try:
                    try:
                        result = self._steps(stack)
                    except _Signalled as s:
                        result = self._stopped_by(f"umwayi got {signal.Signals(s.signum).name}")
                    except KeyboardInterrupt:
                        result = self._stopped_by("umwayi was interrupted (Ctrl-C)")
                    except BaseException as e:
                        self.stop_agent()
                        self.log(f"Agent {self.agent.name} stopped: umwayi hit an unexpected error "
                                 f"({type(e).__name__})", "the agent was stopped before umwayi exited", NOT_LOGGED)
                        self._settle(None)  # a crash settles too, after the stop and before the lock is released
                        raise
                    finally:
                        self.stop_agent()  # on every path, and anything it left in its process group; before the lock is released
                except _Signalled as s:  # a signal while stopping or logging: the agent is stopped by now
                    result = self._stopped_by(f"umwayi got {signal.Signals(s.signum).name}")
                return self._settle(result)  # every way out settles the reservation, after the agent is stopped
        finally:
            for sig, handler in previous.items():
                signal.signal(sig, handler)
            if self._old_sigint is not None:
                signal.signal(signal.SIGINT, self._old_sigint)
                self._old_sigint = None
            self._restore_terminal()

    def _stopped_by(self, what: str) -> Result:
        was_running = self.proc is not None
        self.stop_agent()
        a = self.agent
        head = what[:1].upper() + what[1:]
        if was_running:
            whom = "the agent and its descendants" if self._shares_terminal() else "the agent and its process group"
            why = self.log(f"Agent {a.name} was stopped: {what}", f"{whom} were stopped "
                           "(SIGTERM, then SIGKILL after 10 s)", NOT_LOGGED)
            return self.result(2, [f"{head}, so agent {a.name} was stopped (exit 2)."], why)
        why = self.log(f"Agent {a.name} did not start: {what}", "nothing had been started", "Nothing was started.")
        return self.result(2, [f"{head} before agent {a.name} started. Nothing was started (exit 2)."], why)

    # ------------------------------------------------------------ steps

    def _steps(self, stack: ExitStack) -> Result:
        a, root = self.agent, self.root
        not_started = f"Agent {a.name} was not started."

        # 2. the kill switch, before anything else
        st = kill.state(root)
        if kill.stopped(st):
            why = self.log(f"Agent {a.name} did not start: {kill.short(st)}",
                           "the kill switch was checked before anything else",
                           "Nothing was started. No rule was asked and no queue item was added.")
            return self.result(3, [rules.ASK, "Rule: (none)", f"Reason: {kill.reason(st)}", not_started], why)

        # 3. the rules, action agent_run, one entry through the same check as `umwayi check`
        if self.mode == LOGIN:  # 10.R12.9: its own action type, so a rule for starts never allows a sign-in
            action = {"type": "agent_login", "agent": a.name, "platform": a.platform, "transport": a.transport}
        else:
            action = {"type": "agent_run", "agent": a.name, "platform": a.platform, "mode": self.mode,
                      "transport": a.transport}
        decision, logged = rules.check_and_log(json.dumps(action), root / "rules.yaml", root, self.clock(),
                                               kill_state=st)
        verdict = [decision.answer, f"Rule: {decision.rule_id or '(none)'}", f"Reason: {decision.reason}"]
        if not logged:
            return Result(2, verdict + [f"{not_started} The logbook could not record the check, so nothing "
                                        "is started (exit 2)."])
        if decision.answer == rules.NO:
            return Result(2, verdict + [not_started])
        if decision.answer != rules.YES:
            if self.mode == RUN and self.read_only_run():  # G-0716q (E42-11, E42-31, E42-54): a judge's own refused start is no question for the owner
                return Result(3, verdict + [not_started, JUDGE_NO_ROW])
            return Result(3, verdict + [not_started, self._ask_owner()])

        # 4. the run lock. G-0256 (L-01): a helper that a goal supervisor started (it was given a run id) takes it shared, and
        # the lock of its own worktree exclusive: two goal helpers may run at once, never two in one worktree.
        try:
            beside = self.mode == RUN and logbook.supervised_run(root) is not None
            # G-0677p (e2e32: u-guide, u-copilot, u-codex, u-vibe ended exit 3 with 0 chars): a read only run of the panel (a judge,
            # a tester or a guide read: mode RUN, an agent that cannot write, the marked environment of the panel) takes the root lock
            # shared, like a goal helper. Two judges of one round then run together and beside a builder. Never the worktree lock:
            # a builder and a writer stay exclusive, and a writer is still refused beside a reader.
            reading = self.mode == RUN and not beside and self.read_only_run()
            stack.enter_context(runlock.held(root, shared=beside or reading))
            if beside:
                # 2026-12-13: the tester and the guide's check of one task run side by side in one worktree. Both only
                # read, so the supervisor starts them as readers of the worktree's lock (UMWAYI_WORK_READER=1). A builder
                # takes it alone, as before, so a reader and a builder are never in one worktree.
                reader = os.environ.get("UMWAYI_WORK_READER") == "1"
                stack.enter_context(runlock.held(root, runlock.work_lock_name(a.workdir), shared=reader))
        except (runlock.RunLockBusy, runlock.RunLockUnavailable) as e:
            busy = isinstance(e, runlock.RunLockBusy)
            reason = runlock.BUSY_REASON if busy else runlock.unavailable_reason(e)
            if busy and getattr(e, "holder", ""):  # G-0681d: the refusal names who holds the lock (a short note: a pid and the first words)
                reason += f" Held by: {e.holder}."
            short = "another umwayi run holds the run lock" if busy else "the run lock could not be taken"
            why = self.log(f"Agent {a.name} did not start: {short}", "the kill switch, the rules, then the run lock",
                           "Nothing was started.")
            return self.result(3, [rules.ASK, "Rule: (none)", f"Reason: {reason}", not_started], why)

        # 5. every gate check, again, just before the start
        gate = gate_checks(a, root, mode=self.mode)
        if self.mode == LOGIN:
            return self._login(gate, decision)
        if not gate.gated:
            why = self.log(f"Refused agent {a.name}: not gated ({gate.reason()})",
                           "the kill switch, the rules (Yes), the run lock, then the gate checks", "Nothing was started.")
            lines = [f"{'ok' if c.ok else ('no' if c.ok is False else 'not run')}: {c.name}: {c.detail}"
                     for c in gate.checks]
            lines.append(f"Refused: agent {a.name} cannot be gated, so it was not started (exit 2).")
            if gate.reason().startswith("login: ") and can_login(a):  # run and chat never sign in themselves
                lines.append(f"Run umwayi agent login {a.name} to sign in.")
            return self.result(2, lines, why)

        # 5b. Claude Code ACP chat or OpenCode chat: the private canary folder, a fresh token and the inline settings
        if self._claude_acp() or self._opencode():
            problem = self._prepare_canary(stack)
            if problem is not None:
                why = self.log(f"Refused agent {a.name}: not gated ({problem})",
                               "the kill switch, the rules (Yes), the run lock, the gate checks, then the canary",
                               "Nothing was started.")
                return self.result(2, [f"Refused: {problem}, so agent {a.name} was not started (exit 2)."], why)

        # 5b2. a Muse run that writes (the owner, 2026-12-12): the hook file in the run folder and the mark file of this run
        if a.platform == "muse" and a.writes:
            problem = self._prepare_muse_hook(stack)
            if problem is not None:
                why = self.log(f"Refused agent {a.name}: not gated ({problem})",
                               "the kill switch, the rules (Yes), the run lock, the gate checks, then the hook file of a Muse run that writes",
                               "Nothing was started.")
                return self.result(2, [f"Refused: {problem}, so agent {a.name} was not started (exit 2)."], why)

        # 5c. the budget governor (B.R3.1): the logbook, units.yaml and its change entry, the limits, budget_check,
        # the telemetry receiver of a Claude Code start, then the reserve entry. The start entry comes after it.
        refused = self._reserve()
        if refused is not None:
            return refused

        # 5d. G-0548: a Bedrock run keeps its prompt in a private file (never in the argument list)
        bedrock = None
        if a.platform in BEDROCK_PLATFORMS and self.mode == RUN:  # G-0557: the Aider route has a private folder with its prompt and files too
            bedrock = self._prepare_bedrock(stack)
            if isinstance(bedrock, str):
                why = self.log(f"Refused agent {a.name}: {bedrock}", "the gate checks and the budget steps passed, then the private prompt file of the Bedrock run was made",
                               "Nothing was started.")
                return self.result(2, [f"Refused: {bedrock}, so agent {a.name} was not started (exit 2)."], why)

        # 6. the argument list, from the platform table only
        try:
            argv, stdin_text = build_argv(a, self.mode, gate.command_path, root, python_path(), prompt=self.prompt,
                                          model=self.options.model, effort=self.options.effort, sandbox=self._sandbox(),
                                          broker=self._broker_start(), scope=self.scope_file, task_id=self.task_id,
                                          session=self.session, bedrock=bedrock)
        except BrokerNotStarted:  # W78 step 5: not confined, reason `broker`; never a fallback to cooperative
            why = self.log(f"Refused agent {a.name}: not confined (broker)", "the enforcement broker of the run could not be started",
                           "Nothing was started.")
            return self.result(2, [f"refused: not confined (broker). Allowed next: look at why the broker did not start; the owner chooses "
                                   f"the mode of agent {a.name} by hand. {not_started} (exit 2)"], why)
        try:
            argv = self._confine_argv(argv)
        except confine.ConfineRefused as e:  # W78 step 6: not confined, a fixed reason; never a fallback to cooperative
            self._broker_end()
            why = self.log(f"Refused agent {a.name}: not confined ({e.reason})", "Landlock confinement of the run could not be set up",
                           "Nothing was started.")
            return self.result(2, [f"{confine.refusal(e.reason)} {not_started} (exit 2)"], why)

        # 7. the start entry first, then the start
        how = f"{a.platform}, {a.transport}" + (", chat" if self.mode == CHAT else "")
        from umwayi import enforce  # W78: late, because umwayi.enforce reads agents.yaml through this module
        why = self.log(f"Started agent {a.name} ({how}): {gate.command_path}",
                       f"rule {decision.rule_id or '(none)'} gave Yes for agent_run ({self.mode}); the run lock is held; "
                       f"every gate check passed (version {_show(gate.version)}"
                       + (f", plan: {gate.plan})" if gate.plan else ")")
                       + (f"; options: {self.options.text()}" if self.options.used else "")
                       + (f"; working folder: worktree {self.worktree}" if self.worktree else "")
                       + f"; {enforce.mode_text(root, a.name, today=self.clock())}"
                       + (f"; {token_line(a.token_env)}" if getattr(self, "token_seat", False) or cooperative_token_wanted(a, os.environ) else ""), NOT_LOGGED)
        if why is not None:
            return self.result(2, [f"{not_started} The logbook could not record the start, so nothing is started "
                                   "(exit 2)."], why)
        if self.mode == CHAT:
            self._queue_summary()
        self.tool_mark = toolcheck.mark(root) if self._c2() else None  # W41 C2: the entries of this run start here
        try:
            self._start(argv, a.workdir, stdin_text)
        except OSError:
            why = self.log(f"Agent {a.name} could not start", "the program could not be started", "Nothing ran.")
            return self.result(2, [f"Agent {a.name} could not be started (exit 2)."], why)

        # 8. watch, 9. the end; 10. the watched files, read before the start and again after the end (W78 step 3, W41 C1)
        guard_before = watched.snapshot(root)
        return self._guard_check(guard_before, self._muse_gate_seen(self._watch()))

    def _prepare_bedrock(self, stack: ExitStack):
        """G-0548: for a Bedrock run, a private folder (mode 0700) with the messages file (mode 0600) that holds the prompt; the argument list
        names it as `file://PATH`, so the prompt and every secret stay off the command line. The folder goes on every way out. Returns
        `(path, region, profile)`, or a fixed sentence when the file cannot be made (then nothing starts). The region is `providers.bedrock.region`
        of units.yaml, else us-east-1; it is an argument, never an environment word."""
        try:
            folder = _real(_canary_folder())
        except OSError:
            return "the private folder of the Bedrock run could not be made"
        stack.callback(_remove_canary_folder, folder)
        if self.agent.platform == "bedrock-aider":  # G-0557: the prompt, the model files and the private HOME go in the folder (aiderbedrock.prepare); never in the argument list
            return self._prepare_aider(folder)
        path = os.path.join(folder, "messages.json")
        try:
            fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                f.write(routeplatform.bedrock_messages(self.prompt))
        except (OSError, ValueError):
            return "the prompt file of the Bedrock run could not be written"
        provider = getattr((self.budget or {}).get("units"), "providers", {}).get("bedrock")
        return path, getattr(provider, "region", None) or routeplatform.BEDROCK_REGION, getattr(provider, "profile", None)

    def _prepare_aider(self, folder: str):
        """G-0557: the private files of an Aider run (`aiderbedrock.prepare`: the prompt in a 0600 file, the model files, a private HOME with no login folder). Returns `(prompt path, region, profile)` like `_prepare_bedrock`, or a fixed sentence (then nothing starts). The child environment is
        `aiderbedrock.environment(folder, {AWS_REGION}, proxy)`, made in `_start`; the folder is kept as `self.aider_private`."""
        try:
            self.aider_proxy = proxyaccess.found(os.environ, (self.budget or {}).get("run"))  # G-0565: the token of this run (TOKEN~RUN); G-0560: no .aws folder or link in the private HOME; the credential proxy of the launcher, or no run
            text, kept, left, base = aiderbedrock.fit_prompt(self.prompt, self.agent.workdir, self.agent.model, aiderbedrock.cap_of(self.root, self.agent.model))  # G-0714c: the files Aider adds for the prompt must fit the body cap of the model
            cap = aiderbedrock.cap_of(self.root, self.agent.model)
            own = [f for f in aiderbedrock.own_files(self.prompt) if f in left]
            if own or base > cap - aiderbedrock.BODY_SLACK:
                size = base + sum(aiderbedrock.tracked_sizes(self.agent.workdir).get(f, 0) for f in own)
                return (aiderbedrock.TOO_BIG_LINE % (size, cap)).rstrip(".")
            if left:
                print(f"Aider on Bedrock: the request was fitted to the {cap} byte limit of {self.agent.model}: {len(left)} file(s) named in the task stay out of the chat ({', '.join(left[:5])}), {len(kept)} stay in.", file=sys.stderr)
            made = aiderbedrock.prepare(folder, text, self.agent.model, self.aider_proxy)
        except ValueError as e:
            return str(e).rstrip(".")
        except OSError:
            return "the private files of the Aider run could not be made"
        provider = getattr((self.budget or {}).get("units"), "providers", {}).get("bedrock")
        region = getattr(provider, "region", None) or routeplatform.BEDROCK_REGION
        profile = getattr(provider, "profile", None)
        self.aider_private = folder
        self.aider_parent = {"AWS_REGION": region}
        return str(made["prompt"]), region, profile

    def _bedrock_report(self):
        """G-0548: the usage report of a finished Bedrock run, in the shape `units.reading` takes (token counts by model and type), or None
        when the reply gave none. Token counts only: never a word of the reply."""
        # G-0687e (R1-27): a run that printed no count is read from the proxy's own total. G-0714e (E39-35): the proxy's count is exact and Aider's is the
        # upper end of a rounded display, so for the Aider route the proxy's total comes first
        own, proxied = getattr(self, "route_usage", None), proxyaccess.run_tokens(os.environ, (getattr(self, "budget", None) or {}).get("run"))
        usage = (proxied or own) if self.agent.platform == "bedrock-aider" else (own or proxied)
        model = self.agent.model
        if isinstance(model, str) and model.startswith(BEDROCK_OPENCODE + "/"):
            model = model.split("/", 1)[1]  # G-0557: the rate rows are keyed by the bare id
        if not usage or not isinstance(model, str):
            return None
        # G-0552: spend counts every input token (input, cache read, cache write, the unsplit rest of totalTokens) at the input rate; the
        # settle line keeps the split (input, cache_read, cache_creation) and shows the unsplit rest under input
        counts = {(model, "input"): routeplatform.bedrock_input_total(usage), (model, "output"): usage.get("output", 0)}
        by_type = {t: n for t, n in usage.items() if t in units.TOKEN_TYPES}
        by_type["input"] = by_type.get("input", 0) + usage.get("unsplit", 0)
        return {"tokens": counts, "by_type": by_type, "models": [model], "requests": 1,
                "accepted": 1, "refused": {}, "invalid": None}

    def _prepare_muse_hook(self, stack: ExitStack) -> str | None:
        """For a Muse run that writes: a private folder with the empty mark file of this run, and `.muse/hooks.json` in the
        run folder, which makes Muse ask umwayi's gate before each tool call (`--trust-workspace` loads it; shown on Muse
        Code 1.4.28, 2026-12-12). None, or why it cannot be prepared (then nothing starts). The hook file and the folder go
        on every way out."""
        import shlex
        a, python = self.agent, python_path()
        if python is None:
            return "the path of the Python running umwayi is not known"
        try:
            folder = _real(_canary_folder())
        except OSError:
            return "the private folder of the run could not be made"
        stack.callback(_remove_canary_folder, folder)
        mark = os.path.join(folder, "mark")
        if not muse.make_mark(mark):
            return "the mark file of the run could not be made"
        command = shlex.join([python, str(hook_path("muse")), "--root", os.path.realpath(str(self.root)),
                              "--platform", "muse", "--no-ask", "--mark", mark])
        try:
            text = muse.write_hook_file(a.workdir, command)
        except muse.MuseRefused as e:
            return str(e)
        self.muse_hook = (text, mark)
        stack.callback(muse.remove_hook_file, a.workdir, text)
        return None

    def _muse_gate_seen(self, result: Result) -> Result:
        """After a Muse run that writes: the hook file is taken away, and the run counts only when the gate was asked at
        least once and the hook file is still the one umwayi wrote. Otherwise one logbook entry and exit 2, whatever the
        run itself said: what it wrote was not seen by the gate. Nothing is undone."""
        hook = getattr(self, "muse_hook", None)
        if hook is None:
            return result
        text, mark = hook
        same = muse.remove_hook_file(self.agent.workdir, text)
        word = None if same and muse.gate_was_asked(mark) else (muse.HOOK_FILE_CHANGED if not same else muse.HOOK_NOT_CONFIRMED)
        if word is None:
            return result
        a = self.agent
        why = self.log(f"The run of agent {a.name} is not confirmed: {word}",
                       "after the run the mark file of the gate and the hook file in the run folder were read; nothing was undone", NOT_LOGGED)
        lines = list(result.lines) + [f"refused: {word}. {muse.NEXT_STEP[word]} (exit 2)"]
        if why is not None:
            lines.append(f"The logbook could not record it: {why}")
        return Result(2, lines)

    def _guard_check(self, before: dict, result: Result) -> Result:
        """A watched file (umwayi/watched.py) that changed during the run is a finding: one logbook entry, one queue row, and
        exit 2 even when the run itself ended well. Nothing is undone. The names are the fixed ones of the list, never a path.
        A login is not a run of a helper."""
        if self.mode == LOGIN:
            return result
        names = watched.changed(before, watched.snapshot(self.root))
        if not names:
            return result
        a, shown = self.agent, ", ".join(names)
        why = self.log(f"Guard files changed during the run of agent {a.name}: {shown}",
                       "the watched files were read before the start and again after the end; nothing was undone", NOT_LOGGED)
        row = ""
        try:
            r, added = taskqueue.add_once(self.root, "decision", f"Guard files changed during a run of agent {a.name}",
                                          f"{shown} changed while the agent ran. Look at it and at the logbook; nothing was "
                                          "undone. Answer when you have checked it.", self.clock())
            row = f" Queue item {r.id}." if added else f" Queue item {r.id} already asks about it."
        except UmwayiError:
            row = " The queue item could not be added."
        line = f"A guard file changed during the run: {shown}. Nothing was undone.{row} (exit 2)"
        return self.result(2, list(result.lines) + [line], why)

    # ------------------------------------------------------------ the budget governor (B.R1, B.R2, B.R3)

    def _budget_log(self, added: str, checked: str, not_done: str) -> str | None:
        """One `umwayi budget` entry through the checked append. None, or why it could not be written.
        G-0716o (E42-03, Q-1698 and Q-1695: the settle of a 68 s run met a busy logbook lock, `its reservation counts in full`, and the run was charged the
        whole 600 UU cap): a busy lock is tried once more after a short wait (`logwrite.append`); the reserve, settle and every other budget entry use it."""
        self._log_busy = False
        try:
            logwrite.append(self.root, budget.entry(self.clock(), added, checked, not_done))
        except UmwayiError as e:
            self._log_busy = isinstance(e, logbook.LogbookBusy)  # G-0716r: busy is raised before anything is written, so a kept copy cannot double
            return str(e).rstrip(". ")
        return None

    def _flush_settles(self, led):
        """G-0716r (E42-03): the settle entries kept by `_settle_kept` (a settle that met a busy logbook twice) are written now, each once, only for a
        run the ledger still holds open. One line per entry says the figure and its tag. Returns the ledger to use (read again after a write). Never raises."""
        try:
            kept = logwrite.pending(self.root)
            if not kept:
                return led
            open_ids = {r.run for r in led.open_runs()}
            wrote = False
            for p in kept:
                if p["run"] not in open_ids:
                    logwrite.drop_pending(self.root, p["run"])
                    continue
                if self._budget_log(p["added"], p["checked"], p["not_done"]) is not None:
                    break
                logwrite.drop_pending(self.root, p["run"])
                wrote = True
                print(f"Budget: run {p['run']} settled late at the {p['tag']} figure of {units.uu(p['micros'])} UU ({p['micros']} micros): its settle met a busy "
                      "logbook twice and was kept until now; the run's end was proven by its own record.", file=sys.stderr)
            return budget.read_ledger(self.root) if wrote else led
        except Exception:  # noqa: BLE001  a held reservation is the old, safe state
            return led

    def _settle_kept(self, added, checked, not_done, reading) -> bool:
        """G-0716r: keep the settle entry of this run for the next start, only when the logbook was busy (nothing written) and the run's process has ended."""
        proc = getattr(self, "proc", None)
        if not getattr(self, "_log_busy", False) or proc is None or proc.poll() is None:
            return False
        return logwrite.keep_pending(self.root, self.budget["run"], added, checked, not_done, reading.tag, reading.micros)

    def _reserve(self) -> Result | None:
        """The budget steps before the start entry. None when the run may start (self.budget is set), else the
        refusal. Nothing is reserved until the reserve entry is written, so a refusal here has nothing to settle."""
        a, root = self.agent, self.root
        not_started = f"Agent {a.name} was not started."
        # 1. the logbook is intact and writable (2): the ledger is read with read_checked (the whole-file hash and the
        # chain), and every entry below goes through the checked append, which refuses a logbook it cannot write.
        # 2. units.yaml (64) and the ledger (2); a change is logged before it is first used (2 if it cannot be)
        try:
            u = units.load(root, self.clock())
        except ConfigError as e:
            why = self.log(f"Refused agent {a.name}: units.yaml is not valid", "the gate checks passed, then units.yaml "
                           "was validated", "Nothing was started.")
            return self.result(64, [str(e)], why)
        if a.platform == "opencode" and opencode_route_is_free(a.provider) and not u.public:
            why = self.log(f"Refused agent {a.name}: {PRIVATE_REPO_NAMED}", "the gate checks passed, then the root was checked for the "
                           "owner's public mark before a free route", "Nothing was started.")
            return self.result(2, [f"agent: {PRIVATE_REPO_NAMED}: only a root the owner marked public (public: true in units.yaml) may go over a "
                                   f"free route. {not_started} (exit 2)"], why)
        if is_bedrock_route(a) and (not u.public or "bedrock" not in u.providers):  # G-0557: both harness routes too. G-0548: public work only (the owner's credit rule), and the owner declares the provider first
            word = PRIVATE_REPO_NAMED if not u.public else "provider_unknown"
            why = self.log(f"Refused agent {a.name}: {word}", "the gate checks passed, then the public mark and the bedrock provider of units.yaml were checked",
                           "Nothing was started.")
            return self.result(2 if not u.public else 3, [f"agent: {word}: Bedrock runs only in a root marked public: true, with a `bedrock` provider "
                                                         f"in units.yaml (docs/bedrock.md). {not_started} (exit {2 if not u.public else 3})"], why)
        if a.platform == "muse":  # M2 part 2, step 3: the public mark, the acceptance and the stop line, before anything is reserved or started
            try:
                readings = credits.read(root)
            except ConfigError:
                readings = {}  # a broken credits.yaml is no reading: the stop line then asks
            blocked = muse.gates(u, readings, self.clock(), none_day=muse.no_credits_day(root))
            if blocked is not None:
                code, reason, text = blocked
                why = self.log(f"Refused agent {a.name}: {reason}", "the gate checks passed, then the public mark, the acceptance and the stop "
                               "line of the provider were checked", "Nothing was started.")
                return self.result(code, [f"agent: {text} {not_started} (exit {code})"], why)
        cap_uu = self.options.cap_uu
        if cap_uu is not None:  # units.yaml may have changed since run_agent read it: the cap is checked again
            problem = budget.cap_problem(u, cap_uu)
            if problem is not None:
                why = self.log(f"Refused agent {a.name}: {problem}", "the gate checks passed, then --cap-uu was "
                               "checked against units.yaml", "Nothing was started.")
                return self.result(64, [f"agent: {problem}. {not_started}"], why)
        try:
            led = budget.read_ledger(root)
            led = self._flush_settles(led)  # G-0716r (E42-03): a settle kept after a busy logbook is written before this run reserves
        except UmwayiError as e:
            return Result(2, [f"{str(e).rstrip('. ')}. {not_started} (exit 2)"])
        if is_bedrock_route(a):  # G-0557: the Aider route too. G-0554: the OpenCode route stops at the same 5 percent. G-0551: the stop at 5 percent of the credits, read from credits.yaml and the ledger (local files only, no AWS call)
            try:
                readings = credits.read(root)
            except ConfigError:
                readings = None  # a broken credits.yaml is no reading
            stop = bedrockgate.check(readings, led, self.clock(), budget.harness_names(root))  # G-0557: the spend of OpenCode on Bedrock counts too
            if stop is not None:
                why = self.log(f"Refused agent {a.name}: {stop}", "the gate checks passed, then the public mark, then the credit reading and the ledger "
                               "were checked against the 5 percent stop", "Nothing was started.")
                code = 3 if stop == bedrockgate.NO_READING else 2
                return self.result(code, [f"agent: {stop}. {not_started} (exit {code})"], why)
        change = budget.pending_change(u, led)
        if change is not None:
            why = self._log_change(u)
            if why is not None:
                return Result(2, [f"units.yaml changed, but the change could not be logged ({why}), so the new values "
                                  f"are not used. {not_started} (exit 2)"])
        # 3. the reservation against per_day, per_agent_per_day and per_platform_per_day (3)
        day = self.clock()
        f = budget.fit(led, u, a.name, ledger_platform(a), day, cap_uu)
        if not f.ok:
            text = budget.refused_text(a.name, f)
            why = self.log(text, "the kill switch, the rules (Yes), the run lock, the gate checks, then the budget "
                           "limits", "Nothing was started.")
            return self.result(3, [f"{text}. {not_started} (exit 3) See umwayi budget status."], why)
        if cap_uu is not None and a.platform != "claude-code":
            # W9.R15.5: umwayi reads no cost from this platform, so the cap is only the reservation. A run whose
            # declared or worst-case reading is above the cap is refused here, before the budget_check rule.
            reading = units.reading(u, ledger_platform(a), None, True, f.need)  # G-0579: Bedrock OpenCode is read as `bedrock`
            if reading.micros > f.need:
                text = budget.cap_refused_text(a.name, ledger_platform(a), cap_uu, reading)
                why = self.log(text, "the kill switch, the rules (Yes), the run lock, the gate checks, the budget "
                               "limits, then the reading of this platform against the cap", "Nothing was started.")
                return self.result(3, [rules.ASK, "Rule: (none)", f"Reason: {text}", f"{not_started} (exit 3) See "
                                       "umwayi budget status."], why)
        # 4. budget_check in the rules (Yes on; No 2; Ask me first 3 with one queue item, once)
        need_uu = units.uu(f.need)
        action = {"type": "budget_check", "agent": a.name, "platform": a.platform, "reserve_uu": need_uu,
                  "left_today_uu": f.left_today_uu()}
        decision, logged = rules.check_and_log(json.dumps(action), root / "rules.yaml", root, self.clock(),
                                               kill_state=kill.state(root))
        verdict = [decision.answer, f"Rule: {decision.rule_id or '(none)'}", f"Reason: {decision.reason}"]
        if not logged:
            return Result(2, verdict + [f"{not_started} The logbook could not record the budget check, so nothing "
                                        "is started (exit 2)."])
        if decision.answer == rules.NO:
            return Result(2, verdict + [not_started])
        if decision.answer != rules.YES:
            return Result(3, verdict + [not_started, self._ask_budget(need_uu)])
        # 5. the receiver of a Claude Code start, then the reserve entry
        receiver = None
        if a.platform == "claude-code":
            receiver = telemetry.Receiver(secrets.token_hex(telemetry.SECRET_BYTES),
                                          os.environ.get(telemetry.CAPTURE_ENV) or None)
            try:
                receiver.start()
            except OSError:
                receiver.stop()
                what = ("the telemetry capture file could not be made (it must be a new file with an absolute path)"
                        if os.environ.get(telemetry.CAPTURE_ENV) else "the telemetry receiver could not start")
                why = self.log(f"Refused agent {a.name}: {what}", "the budget limits and budget_check passed, then "
                               "127.0.0.1 was asked for a free port", "Nothing was started.")
                return self.result(2, [f"Refused: {what}, so agent {a.name} was not started (exit 2)."], why)
        # the supervisor's id. When a reservation has it already (a run inside a run, or a copied id), _reserve_entry takes a
        # fresh id and names the given one as its parent, so the supervisor of that id still counts this run.
        why, late, run = self._reserve_entry(u, logbook.supervised_run(root), day, cap_uu, decision.rule_id)
        if late is not None:  # another run reserved the room between the check above and this write
            if receiver is not None:
                receiver.stop()
            if isinstance(late, str):  # G-0684b: the Bedrock stop line, the same refusal as the check above
                why = self.log(f"Refused agent {a.name}: {late}", "the limits fitted, then the 5 percent stop was checked again under the ledger lock", "Nothing was started.")
                code = 3 if late == bedrockgate.NO_READING else 2
                return self.result(code, [f"agent: {late}. {not_started} (exit {code})"], why)
            trouble.report(root, "budget_race", self.clock())
            text = budget.refused_text(a.name, late)
            why = self.log(text, "the limits fitted, then another run reserved the room before this one was written",
                           "Nothing was started.")
            return self.result(3, [f"{text}. {not_started} (exit 3) See umwayi budget status."], why)
        if why is not None:
            if receiver is not None:
                receiver.stop()
            words = f" ({str(why).strip()[:budget.CAUSE_CHARS]})" if str(why).strip() else ""  # G-0716w (E43-23, Q-1736): the refusal names its cause, so a judge run refused on an unreadable ledger is told
            return self.result(2, [f"{not_started} The reservation could not be logged{words}, so nothing is started "
                                   "(exit 2)."], why)
        self.budget = {"run": run, "micros": f.need, "units": u, "receiver": receiver}
        return None

    def _log_change(self, u) -> str | None:
        """The units.yaml change entry, read and written in one step, so two runs write it once."""
        try:
            with budget.one_step(self.root):
                change = budget.pending_change(u, budget.read_ledger(self.root))
                if change is None:
                    return None
                e = budget.change_entry(self.clock(), change)
                return self._budget_log(e.added, e.checked, e.not_done)
        except UmwayiError as e:
            return str(e).rstrip(". ")

    def _reserve_entry(self, u, given: str | None, day: str, cap_uu, rule_id) -> tuple:
        """The limits are checked again, the run id is chosen and the reserve entry is written in one step
        (budget.one_step), so two runs cannot both take the same room or the same id. `given` is the supervisor's id or
        None. A given id that has a reservation already is not used twice: the run takes a fresh id and its entry names
        the given one as its parent (goalbudget counts it for that run). (why it could not be written or None, the Fit
        that no longer fits or None, the run id)."""
        a = self.agent
        try:
            with budget.one_step(self.root):
                led = budget.read_ledger(self.root)
                f = budget.fit(led, u, a.name, ledger_platform(a), day, cap_uu)
                if not f.ok:
                    return None, f, given
                stop = self._bedrock_stop(led) if is_bedrock_route(a) else None  # G-0684b: the 5 percent stop again under the ledger lock, so two starts side by side cannot both pass before either reserves
                if stop is not None:
                    return None, stop, given
                taken = given is not None and given in led.reserves
                run = given if given is not None and not taken else secrets.token_hex(8)
                why = self._budget_log(
                    budget.reserve_text(run, a.name, ledger_platform(a), f.need, a.provider, a.model),
                    f"the limits per_day, per_agent_per_day and per_platform_per_day fit; rule "
                    f"{rule_id or '(none)'} gave Yes for budget_check" + budget.role_mark(os.environ.get(budget.ROLE_ENV))  # G-0706d (E37-24): the role is on the entry from the start
                    + logbook.supervised_mark(given if taken else None),
                    "Nothing is spent until the agent runs; the rest is released when the run is settled.")
            if taken and why is None:
                trouble.report(self.root, "run_id_taken", self.clock())
            return why, None, run
        except UmwayiError as e:
            return str(e).rstrip(". "), None, given

    def _bedrock_stop(self, led) -> str | None:
        try:
            readings = credits.read(self.root)
        except ConfigError:
            readings = None
        return bedrockgate.check(readings, led, self.clock(), budget.harness_names(self.root))

    def _ask_budget(self, need_uu: int) -> str:
        title = f"Spend up to {need_uu} UU on agent {self.agent.name}?"
        try:
            row, added = taskqueue.add_once(self.root, "decision", title, BUDGET_ASK_RECOMMENDATION, self.clock())
        except UmwayiError as e:
            return f"The queue item could not be added ({str(e).rstrip('. ')})."
        if not added:
            return f"Queue item {row.id} already asks the owner about this. Nothing was added."
        return (f"Added queue item {row.id} (decision) for the owner. Answering it does not start the agent; add a "
                "Yes rule for budget_check to allow it.")

    def _budget_report(self) -> dict | None:
        b = self.budget
        return b["receiver"].totals.report() if b and b["receiver"] is not None else None

    def _budget_tick(self):
        """While the agent runs: None, ("telemetry", why) for an invalid report (2), or ("budget",) above the cap (3)."""
        report = self._budget_report()
        if report is None:
            return None
        if report["invalid"]:
            return ("telemetry", report["invalid"])
        if units.current_micros(self.budget["units"], self.agent.platform, report) > self.budget["micros"]:
            return ("budget",)
        return None

    def _settle(self, result: Result | None) -> Result | None:
        """After the agent was stopped, on every way out: the last reports, then one settle entry (B.R1.6, B.R2.5)."""
        b = self.budget
        if b is None or b.get("settled"):
            return result
        b["settled"] = True
        self.signalled = True  # a signal now must not interrupt the settle; umwayi exits right after it
        a = self.agent
        if getattr(self, "_err_spool", None) is not None and a.platform == "opencode":  # G-0565: the stderr of an OpenCode Bedrock run that ended before `_harness_leak` read it still reaches the old place
            self._read_err_spool()
        report = None
        if b["receiver"] is not None:
            b["receiver"].drain(TELEMETRY_GRACE)  # the agent is stopped: only a report still in flight can arrive
            b["receiver"].stop()
            report = b["receiver"].totals.report()
        oc_bedrock = a.platform == "opencode" and a.provider == BEDROCK_OPENCODE
        if report is None and (a.platform in BEDROCK_PLATFORMS or oc_bedrock):  # G-0557: the Aider route too. G-0548: the usage of the Converse reply, priced at units.yaml models.NAME.input and output
            report = self._bedrock_report()
        if self._broker_end() and result is not None:  # W78 step 5: the broker ended before the run did: every later call was No
            why = self.log(f"Enforcement broker lost during the run of agent {self.agent.name}",
                           "the broker had ended before the run did; every later tool call of the run was refused",
                           "Nothing was undone. No answer is No.")
            result = self.result(2, list(result.lines) + ["The enforcement broker ended before the run did, so every later tool call "
                                                         "was refused (broker_lost, exit 2)."], why)
        if result is not None and self._c2():
            result = self._tool_review(result, report)
        u = b["units"]
        # G-0557, G-0579: an OpenCode run on Bedrock is priced by tokens at the model rates (the `bedrock` reading), never by a declared run of the platform
        # `opencode`, and booked under the ledger platform `bedrock`; no token report gives the unknown worst case (never 0).
        lp = ledger_platform(a)
        reading = units.reading(u, lp, report, self.proc is not None, b["micros"])
        if oc_bedrock and report is None and self.proc is not None:
            reading = units.Reading(reading.tag, reading.micros, "no token report of the answer: settled at the unknown worst case, never at 0 or at a run rate")
        if lp == bedrockgate.PLATFORM and reading.tag == units.UNKNOWN and report is not None and not report.get("invalid"):
            listed = bedrockgate.list_micros(report.get("tokens"))  # Q-1297: tokens known but no units.yaml rate row: the list price of the model, not the flat worst case
            if listed is not None:
                reading = units.Reading(units.DECLARED, listed, "token counts of the agent's own report at the list price of the model (no models rate row in units.yaml)")
        shared = reading
        fast = getattr(self, "fast_end", None)  # Q-1278: a test builds a _Run without go(), so the word may be missing
        if fast is not None and not oc_bedrock:
            reading = units.fast_failure(u, reading, report, *fast)
        settle_args = (budget.settle_text(b["run"], a.name, lp, b["micros"], reading, report), budget.settle_checked(u, reading, report), budget.SETTLE_NOT_DONE)
        why = self._budget_log(*settle_args)
        kept = why is not None and self._settle_kept(*settle_args, reading)  # G-0716r (E42-03)
        if result is None:
            return None
        lines, code = list(result.lines), result.code
        if why is not None:
            now_kept = (f"; it is kept and written at the next start at the {reading.tag} figure of {units.uu(reading.micros)} UU "
                        f"({reading.micros} micros); until then its reservation counts in full, or until umwayi budget settle-lost --by NAME"
                        if kept else "; its reservation counts in full until umwayi budget settle-lost --by NAME")
            return Result(code or 2, lines + [f"The settle of run {b['run']} could not be logged ({why}){now_kept}" + ("." if code else " (exit 2).")])
        if os.environ.get("UMWAYI_SLICE_ID"):  # G-0680f: only inside a driver slice, so the byte pinned goldens of a plain run stay; before the settled line, which stays the last one
            lines.append(budget.settle_note(b["run"], b["micros"], reading))
        lines.append(f"Budget: run {b['run']} settled, {reading.tag} {units.uu(reading.micros)} UU "
                     f"({reading.micros} micros)" + (f", fast failure share {u.failed_fast_share}." if reading is not shared else "."))
        if report is not None and report["invalid"] and code == 0:
            lines.append(f"The telemetry of agent {a.name} was not valid ({report['invalid']}), so its run is settled "
                         "at the full reservation (exit 2).")
            code = 2
        return Result(code, lines)

    def _broker_wanted(self) -> bool:
        """A `claude -p` run under a mode file that says `enforced` has its hook ask the enforcement broker (W78 step 5)."""
        return (self.agent.platform == "claude-code" and self.mode == RUN and not is_claude_acp(self.agent, self.mode)
                and scrub_applies(self.root, self.agent.name, self.clock()))

    def _broker_start(self) -> tuple | None:
        """Start the broker for this run: a private folder, a run table with this run, the socket. Returns (socket path, run id), or
        None when this run is not enforced. A broker that cannot be started is an error of the start (the caller turns it into
        exit 2): the hook never falls back to asking by itself."""
        if not self._broker_wanted() or self.budget is None:
            return None
        from umwayi import broker as brk
        run = self.budget["run"]
        folder = None
        try:
            folder = tempfile.mkdtemp(prefix="umwayi-b", dir="/tmp" if os.path.isdir("/tmp") else None)
            self.broker_folder = folder
            table = os.path.join(folder, "table.json")
            brk.write_table(table, {run: self._broker_row(False)})
            sock = os.path.join(folder, "broker.sock")
            env = {k: os.environ[k] for k in ("PATH", "LANG") if k in os.environ}
            env["PYTHONPATH"] = str(Path(__file__).resolve().parent.parent)
            proc = subprocess.Popen(brk.argv(self.root, table, sock), shell=False, stdin=subprocess.DEVNULL,
                                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, env=env, close_fds=True, pass_fds=())
            self.broker = brk.wait_for(brk.Handle(proc, sock))
        except (OSError, UmwayiError):
            if folder:
                shutil.rmtree(folder, ignore_errors=True)
            raise BrokerNotStarted() from None
        self.broker_table = (table, run)
        return (sock, run)

    def _broker_row(self, ended: bool) -> dict:
        row = {"agent": self.agent.name, "platform": self.agent.platform, "task": "none", "mode": "enforced", "ended": ended}
        if self.scope_file:  # W9.16: the broker applies the scope of the task as `umwayi check --scope` does
            row["scope"] = str(self.scope_file)
        return row

    def _confine_argv(self, argv: list) -> list:
        """W78 step 6 (5b2): a `claude -p` run under a mode file that says `enforced` is started through `umwayi.confine`: Landlock,
        write access only to the work folder, a private temporary folder and the helper's own config, read and execute below the
        system folders and the folders of the command. Only for an agent with `confine: true` in agents.yaml (off by default, so no
        enforced run changes until the owner turns it on). No network rule: Claude Code needs its API. Raises ConfineRefused with a
        fixed reason; the caller refuses the start. Not wanted: the argument list as it is."""
        if not self._broker_wanted() or not self.agent.confine:
            return argv
        # macOS: Seatbelt, which refuses (as before) until the owner's check has set seatbelt.CHECKED_ON_MAC
        seat = confine.platform_is_not_linux() and seatbelt.start_allowed()[0]
        self.token_seat = token_wanted(self.agent, seat)  # G-0059 build 4: _start passes the token variable only then
        if not seat:
            abi = confine.abi_version()
            confine.plan(abi, False)  # unavailable: no Landlock here
        tmp = tempfile.mkdtemp(prefix="umwayi-t", dir="/tmp" if os.path.isdir("/tmp") else None)
        self.confine_tmp = tmp
        source, config = str(Path(__file__).resolve().parent.parent), os.environ.get("CLAUDE_CONFIG_DIR")
        if seat:
            return seatbelt.confined_argv(argv, self.agent.workdir, str(self.root), tmp, os.environ.get("HOME"), sys.executable, source, config)
        read, write = confine.run_paths(argv[0], self.agent.workdir, str(self.root), tmp, os.environ.get("HOME"), sys.executable, source, config)
        return confine.argv(read, write, argv)

    def _confine_end(self) -> None:
        tmp = getattr(self, "confine_tmp", None)
        if tmp:
            shutil.rmtree(tmp, ignore_errors=True)
            self.confine_tmp = None

    def _broker_end(self) -> bool:
        """Mark the run ended in the table, stop the broker and remove its folder. True when the broker had ended before."""
        h = getattr(self, "broker", None)
        if h is None:
            self._confine_end()
            return False
        was_lost = h.lost()
        try:
            from umwayi import broker as brk
            table, run = self.broker_table
            brk.write_table(table, {run: self._broker_row(True)})
        except (OSError, UmwayiError, ValueError):
            pass
        h.stop()
        self.broker = None
        shutil.rmtree(getattr(self, "broker_folder", ""), ignore_errors=True)
        self._confine_end()
        return was_lost

    def _c2(self) -> bool:
        """W41 C2 applies to a `claude -p` run under a mode file that says `enforced`: Claude Code reports its tool calls to the
        receiver, and a call no hook checked is a finding. Other modes and platforms keep today's behaviour."""
        return (self.agent.platform == "claude-code" and self.mode == RUN and not is_claude_acp(self.agent, self.mode)
                and scrub_applies(self.root, self.agent.name, self.clock()))

    def _tool_review(self, result: Result, report) -> Result:
        """The calls the platform reported and no hook checked (umwayi/toolcheck.py). A finding is one logbook entry, one queue
        row and exit 2, as a changed guard file is. When nothing can be told, a line says so and nothing is stopped."""
        a = self.agent
        status, missing = toolcheck.review(self.root, getattr(self, "tool_mark", None), report)
        lines = list(result.lines)
        if status == toolcheck.OK:
            return Result(result.code, lines)
        if status == toolcheck.CANNOT_TELL:
            lines.append("Tool calls the platform reported and no hook checked: cannot tell (no usable report arrived). "
                         "This does not mean every call was checked.")
            return Result(result.code, lines)
        added, checked = toolcheck.entry_lines(a.name, missing)
        why = self.log(added, checked + "; the receiver's own events were read, nothing else", NOT_LOGGED)
        row = ""
        try:
            r, new = taskqueue.add_once(self.root, "decision", f"Unchecked tool calls during a run of agent {a.name}",
                                        f"{len(missing)} tool call(s) ran without a check entry. Look at the logbook; nothing "
                                        "was undone. Answer when you have checked it.", self.clock())
            row = f" Queue item {r.id}." if new else f" Queue item {r.id} already asks about it."
        except UmwayiError:
            row = " The queue item could not be added."
        lines.append(f"{len(missing)} tool call(s) ran without a check entry.{row} Nothing was undone. (exit 2)")
        return self.result(2, lines, why)

    def read_only_run(self) -> bool:
        """G-0677p: True for a run of the panel that only reads (the panel sets READ_RUN_ENV for a judge ask) and of an agent that
        holds no write seat (`writes` is not true). Only then does the run take the root lock shared."""
        return os.environ.get(READ_RUN_ENV) == "1" and getattr(self.agent, "writes", False) is not True

    def _claude_acp(self) -> bool:
        """A Claude Code ACP chat (the canary, the inline settings, the ACP client). Never the sign-in."""
        return self.mode == CHAT and is_claude_acp(self.agent, self.mode)

    def _sandbox(self) -> bool:
        """W41 B1: a Claude Code start under a mode file that says `enforced` passes the sandbox settings. The gate check has
        already refused the start when the settings or the machine cannot do it.

        Not on a Seatbelt start (enforced run 4b, 2026-12-08): macOS does not let a sandbox start another one inside it
        (`sandbox_apply: Operation not permitted`, measured), and Claude Code's own sandbox wraps each shell command in one, with
        failIfUnavailable and no unsandboxed fallback, so every shell command of a confined helper failed and its git checks came
        back unclear. umwayi's Seatbelt profile already confines the whole helper process, shell commands included."""
        if self.agent.confine is True and seatbelt_start_here():
            return False
        return (self.agent.platform == "claude-code" and self.mode != LOGIN
                and scrub_applies(self.root, self.agent.name, self.clock()))

    def _opencode(self) -> bool:
        """An OpenCode chat or run (the plugin's canary, the inline config, the ACP client). Login never gets here."""
        return self.mode in (CHAT, RUN) and self.agent.platform == "opencode"

    def _prepare_canary(self, stack: ExitStack) -> str | None:
        """The canary of this start (10.R11.4, 10.R13.10). None, or why it cannot be prepared (then nothing starts).

        The folder is removed when the stack closes: on every way out, after the agent was stopped.
        """
        if not self._opencode():
            canary = claude_acp_path(CLAUDE_ACP_CANARY)
            if not _regular_file(canary):
                return f"the canary hook {canary} is missing, a link or not a regular file"
        python = python_path()
        if python is None:
            return "the path of the Python running umwayi is not known"
        try:
            folder = _real(_canary_folder())  # the real path: the canary refuses '..' and links are not followed
        except OSError:
            return "the private canary folder could not be made"
        stack.callback(_remove_canary_folder, folder)
        try:
            st = os.lstat(folder)
        except OSError:
            return "the private canary folder could not be made"
        if (not stat.S_ISDIR(st.st_mode) or stat.S_IMODE(st.st_mode) != 0o700 or st.st_uid != os.getuid()
                or _inside(folder, _real(str(self.root))) or _inside(folder, _real(self.agent.workdir))):
            return "the private canary folder is not a private folder outside the root and the workdir"
        token = secrets.token_hex(16)
        self.canary = (folder, token)
        if self._opencode():
            try:
                bp = getattr((self.budget or {}).get("units"), "providers", {}).get("bedrock")
                found = proxyaccess.found(os.environ, (self.budget or {}).get("run"))  # G-0560: the credential proxy of the launcher, or no run; G-0565: the token of this run (TOKEN~RUN)
                self.opencode_proxy = found
                self.opencode_config = opencode_inline_config(self.agent, self.root, token, folder, python,
                                                              no_ask=self.mode == RUN,
                                                              bedrock=(getattr(bp, "region", None), None, proxyaccess.endpoint(found) if found else None))
            except OpenCodeRefused as e:
                return str(e).rstrip(". ")
            return None
        self.meta = claude_acp_session_meta(python, self.root, folder, token)
        return None

    def _gate_ready(self) -> bool:
        """The first gate is confirmed when the canary file of this start exists. Its content is never read."""
        return self.canary is not None and os.path.exists(os.path.join(self.canary[0], self.canary[1]))

    def _opencode_ready(self) -> bool:
        """The plugin's canary is confirmed when the file in the private folder holds exactly the token of this start.

        A regular file only (no link), at most OPENCODE_CANARY_READ bytes read; a different or longer text is not it.
        """
        if self.canary is None:
            return False
        path = os.path.join(self.canary[0], OPENCODE_CANARY_NAME)
        try:
            if not stat.S_ISREG(os.lstat(path).st_mode):
                return False
            with open(path, "rb") as f:
                data = f.read(OPENCODE_CANARY_READ)
        except OSError:
            return False
        return data == self.canary[1].encode("ascii")

    def _ask_owner(self) -> str:
        if self.mode == LOGIN:
            title, recommendation = f"Log in agent {self.agent.name}?", LOGIN_ASK_RECOMMENDATION
        else:
            title, recommendation = f"Start agent {self.agent.name} ({self.mode})?", ASK_RECOMMENDATION
        try:
            row, added = taskqueue.add_once(self.root, "decision", title, recommendation, self.clock())
        except UmwayiError as e:
            return f"The queue item could not be added ({str(e).rstrip('. ')})."
        if not added and row.status != "open":
            return f"The owner answered No to this in queue item {row.id}, and that No still stands. Nothing was added."
        if not added:
            return f"Queue item {row.id} already asks the owner about this. Nothing was added."
        if self.mode == LOGIN:
            return (f"Added queue item {row.id} (decision) for the owner. Answering it does not start the login; "
                    "add a Yes rule for agent_login to allow it.")
        return (f"Added queue item {row.id} (decision) for the owner. Answering it does not start the agent; "
                "add a Yes rule for agent_run to allow it.")

    def _queue_lines(self) -> list:
        """The open queue in a few lines (the chat summary, and `:queue` in an ACP chat). Never raises for a bad queue."""
        try:
            rows = taskqueue.list_rows(self.root, status="open") if (self.root / taskqueue.QUEUE_NAME).exists() else []
            lines = [f"Open in the queue: {len(rows)} item(s)."]
            lines += [f"  {r.id} ({r.kind}): {_one_line(r.title, 120)}" for r in rows[:QUEUE_SUMMARY_ROWS]]
            if len(rows) > QUEUE_SUMMARY_ROWS:
                lines.append(f"  ... and {len(rows) - QUEUE_SUMMARY_ROWS} more: umwayi queue list --status open")
        except UmwayiError as e:
            lines = [f"The queue could not be read ({_one_line(str(e).rstrip('. '), 200)})."]
        return lines

    def _queue_summary(self) -> None:
        """Chat: what waits for the owner, printed before the agent starts. Never blocks the chat."""
        lines = self._queue_lines()
        if self.agent.transport == ACP:
            lines.append(f"Starting an ACP chat with agent {self.agent.name}. Every tool call it makes is checked by "
                         "the layer 9 hook, and every permission it asks for by the rules. Nothing of the "
                         "conversation is logged.")
            if self._claude_acp():
                lines.append(f"Nothing you type is sent until the hook is confirmed in the session (at most "
                             f"{acp.GATE_WAIT:.0f} s).")
            if self._opencode():
                lines.append(f"Nothing you type is sent until the plugin is confirmed in the session (at most "
                             f"{acp.GATE_WAIT:.0f} s).")
        else:
            lines.append(f"Starting a chat with agent {self.agent.name}. Every tool call it makes is checked by the "
                         "layer 9 hook. Nothing of the conversation is logged.")
        out = self.out or sys.stdout
        out.write("\n".join(lines) + "\n")
        out.flush()

    # ------------------------------------------------------------ the child

    def _start(self, argv: list, cwd: str, stdin_text: str | None) -> None:
        """The only place this module starts an agent: an argument list, no shell.

        run: its own session and process group, stdin /dev/null or the prompt.
        chat, transport cli: the owner's terminal unchanged and umwayi's process group; Ctrl-C reaches the agent only.
        chat, transport acp: its own session and process group, stdin and stdout are the ACP pipes, stderr is
        umwayi's; umwayi keeps the terminal and handles Ctrl-C itself (session/cancel).
        """
        shares_terminal = self._shares_terminal()
        if shares_terminal:
            self._save_terminal()
            self._old_sigint = signal.signal(signal.SIGINT, self._sigint_while_chatting)
        new_session = not shares_terminal
        if shares_terminal:
            stdin, stdout = None, None
        elif self.mode == CHAT or self._opencode():  # ACP (an OpenCode run too: the prompt goes over the pipe)
            stdin, stdout = subprocess.PIPE, subprocess.PIPE
        elif self.mode == RUN and (self.agent.platform == "muse" or self._route()):
            # A Muse run is scanned for the model_gone words, so its standard output goes through a pipe; every byte
            # is still written to the terminal as it arrives. Standard error stays inherited.
            # G-0387: a route run is read to its end too (its reply and its session id are in the JSON it prints); only the reply is written.
            stdin, stdout = (subprocess.DEVNULL if stdin_text is None else subprocess.PIPE), subprocess.PIPE
        else:
            stdin, stdout = (subprocess.DEVNULL if stdin_text is None else subprocess.PIPE), None
        # W78 step 2: the scrub and the run marker apply only to a start under a mode file that says `enforced`. A start with no
        # mode file (today's default), or a cooperative one, keeps the old environment and gets no marker.
        enforced = scrub_applies(self.root, self.agent.name, self.clock())
        if self.mode == LOGIN and self.agent.platform == "claude-code":
            env = login_env(os.environ)  # the allow list plus only what a browser sign-in needs (10.R12.9)
        elif self.mode == RUN and self.agent.platform == "bedrock-aider" and getattr(self, "aider_private", None):
            env = aiderbedrock.environment(self.aider_private, getattr(self, "aider_parent", {}), getattr(self, "aider_proxy", None))  # G-0557, G-0560: AWS_REGION, fixed words and the proxy words only
        elif self._opencode():
            env = opencode_env(os.environ, self.opencode_config)  # the allow list of 10.R13.4 and the inline config
            if self.mode == RUN and getattr(self, "opencode_proxy", None):  # G-0560: the two dummy words and the local token of the credential proxy; no real key
                env.update(proxyaccess.harness_env(self.opencode_proxy))
            if self.mode == RUN and getattr(self, "prompt", None) is not None and os.environ.get("UMWAYI_OPENCODE_OWN_DB") != "0" and opencodesession.ensure_dir(self.root):  # G-0450: the agent's own database; a planted OPENCODE_DB of the environment is still never passed
                env["OPENCODE_DB"] = opencodesession.db_path(self.root, self.agent.name) or ""
                if not env["OPENCODE_DB"]:
                    del env["OPENCODE_DB"]
        elif self._claude_acp():
            env = child_env(os.environ)  # the allow list of 10.R11.9
        elif enforced:
            env = enforced_env(os.environ, self.agent)  # W78 step 2: the allow list and env_keep, no deny list
        elif self.agent.platform == "claude-code":
            env = claude_env(os.environ)  # umwayi's environment minus the credential names (10.R12.6)
        elif self.agent.platform == "muse":
            env = muse_env(os.environ)  # umwayi's environment minus the Muse and Meta key variables (M2 part 2, step 2)
        elif self._route():
            env = route_env(os.environ)  # G-0387: minus the credential names of every other service
        else:
            env = kiro_env(os.environ)  # umwayi's environment minus KIRO_API_KEY (10.R12.13)
        if self.mode != LOGIN and self.agent.platform == "claude-code" and not getattr(self, "token_seat", False) \
                and not self._claude_acp():  # G-0402: the cooperative Modal container passes the token by name (cli transport only)
            coop = cooperative_token_pass(os.environ, self.agent)
            env.update(coop)
            self.coop_token = bool(coop)
        if getattr(self, "confine_tmp", None):  # W78 step 6: the helper's temporary files go to its own folder, not /tmp
            env["TMPDIR"] = self.confine_tmp
            # Claude Code writes /tmp/claude-UID and ignores TMPDIR for it; under Seatbelt that open is refused (EPERM, measured 2026-12-08)
            # unless CLAUDE_CODE_TMPDIR names the same private folder.
            env["CLAUDE_CODE_TMPDIR"] = self.confine_tmp
            # git run by the helper reads no global or system config: a confined run may not read the user's ~/.gitconfig, and git stops
            # with an error when it cannot (measured under Seatbelt, 2026-12-08). The same two names umwayi's own git runner sets.
            env["GIT_CONFIG_GLOBAL"] = os.devnull
            env["GIT_CONFIG_NOSYSTEM"] = "1"
            env["GIT_OPTIONAL_LOCKS"] = "0"  # git status writes no index refresh into the root's .git, which the helper may only read
            # git still looks for the user's ignore file (~/.config/git/ignore) and warns twice when the profile refuses it; a tester read
            # those warnings as a doubt and called two git checks unclear (enforced run 2, 2026-12-08). No ignore file is read at all.
            env.update({"GIT_CONFIG_COUNT": "1", "GIT_CONFIG_KEY_0": "core.excludesFile", "GIT_CONFIG_VALUE_0": os.devnull})
        if enforced and self.mode != LOGIN:  # the names the owner listed for this agent, on top of an allow list
            env.update({k: os.environ[k] for k in self.agent.env_keep
                        if k not in env and isinstance(os.environ.get(k), str) and keep_problem(k) is None})
            if getattr(self, "token_seat", False):  # G-0059 build 4: a Seatbelt start of a token agent, nothing else
                env.update(token_pass(os.environ, self.agent, True))
            with_run_marker(env, self.budget["run"] if self.budget else None)
        receiver = self.budget["receiver"] if self.budget else None
        if receiver is not None:  # B.R2.2: this run's own receiver; claude_env and child_env carry no other OTEL_*
            env.update(telemetry.telemetry_env(receiver.server.server_address[1], receiver.secret))
        err_target = None
        if self.mode == RUN and self.agent.platform == "bedrock-aider":
            self._aider_snap = aiderbedrock.snapshot(self.agent.workdir)  # G-0565: the files under the parent of the worktree before the run, to revert an outside edit
        if self._route():
            try:
                self._err_spool = tempfile.TemporaryFile()  # G-0430: the error stream is read after the end (its words name the limit and the class), then written to the old place
                err_target = self._err_spool
            except OSError:
                self._err_spool = None
        elif self.mode == RUN and self.agent.platform == "opencode" and self.agent.provider == BEDROCK_OPENCODE:
            try:
                self._err_spool = tempfile.TemporaryFile()  # G-0565: the stderr of an OpenCode Bedrock run is scanned for credential strings like its stdout (`_harness_leak`), then written to the old place
                err_target = self._err_spool
            except OSError:
                self._err_spool = None
        pwd_before = env.get("PWD")
        with_cwd_pwd(env, cwd)  # G-0662: changes the dict in place, so the env source line test (test_agent_socket_env) sees only the builders
        fact = pwd_fact_line(self.agent.name, pwd_before, env, cwd) if self.mode == RUN and os.environ.get("UMWAYI_SLICE_ID") else None  # G-0672: only inside a driver slice (it sets the id), so a bare run's output stays as the golden files pin it
        if fact:  # G-0670j (Q-1345): on stderr, once per start, so the log shows the cwd the child saw
            try:
                sys.stderr.write(fact + "\n")
                sys.stderr.flush()
            except (OSError, ValueError):
                pass
        self.proc = subprocess.Popen(argv, cwd=cwd, shell=False, start_new_session=new_session, stdin=stdin,
                                     stdout=stdout, stderr=err_target, env=env, close_fds=True, pass_fds=())  # F1c: no inherited file descriptor above 2
        self.started = time.monotonic()
        if stdin_text is not None:
            # Written by a helper thread: a prompt bigger than the pipe buffer, sent to an agent that does not
            # read it, would otherwise block here, and the watcher (kill switch, timeout) would never run.
            threading.Thread(target=_feed, args=(self.proc.stdin, stdin_text.encode("utf-8")),
                             name="umwayi-agent-stdin", daemon=True).start()
        if self.mode == RUN and (self.agent.platform == "muse" or self._route()) and self.proc.stdout is not None:
            self.muse_output = bytearray()
            self._muse_quiet = _QUIET[0] > 0 and self.agent.platform == "muse"
            self._muse_thread = threading.Thread(target=self._muse_drain, name="umwayi-muse-drain",
                                                 daemon=True)
            self._muse_thread.start()

    def _muse_drain(self) -> None:
        """Read a Muse run's standard output to the end: every byte reaches the terminal, and the first
        MUSE_OUTPUT_MAX bytes are kept for the model_gone scan. Never raises."""
        out = self.proc.stdout
        quiet, lines = getattr(self, "_muse_quiet", False), 0
        try:
            while True:
                try:
                    chunk = out.read(8192)
                except (OSError, ValueError):
                    break
                if not chunk:
                    break
                if len(self.muse_output) < MUSE_OUTPUT_MAX:
                    self.muse_output += chunk[:MUSE_OUTPUT_MAX - len(self.muse_output)]
                if quiet:
                    lines += chunk.count(b"\n")
                    continue  # G-0425: the caller only warms the helper; the events are scanned above and not echoed
                if self._route():
                    continue  # G-0387: the JSON of a route run is not echoed: `_route_finish` writes the reply alone after the end
                try:
                    sys.stdout.buffer.write(chunk)
                    sys.stdout.buffer.flush()
                except (OSError, ValueError, AttributeError):
                    try:
                        sys.stdout.write(chunk.decode("utf-8", "replace"))
                        sys.stdout.flush()
                    except (OSError, ValueError):
                        pass
        finally:
            try:
                out.close()
            except (OSError, ValueError):
                pass
            if quiet:
                try:
                    sys.stdout.write(QUIET_LINE % lines + "\n")
                    sys.stdout.flush()
                except (OSError, ValueError):
                    pass

    def _route(self) -> bool:
        """G-0387: this start is a run of a route platform agent."""
        return self.mode == RUN and routeplatform.is_route_platform(self.agent.platform)

    def _route_finish(self) -> None:
        """G-0387: after a route run ended and its pipe is drained: write the reply alone to standard output (so a judge reads its
        verdict line, never the echo of the prompt), keep the session id the CLI printed for the next resume (`self.route_id`, only a
        whole UUID) and whether the output held a limit pattern (`self.route_limit`, a yes or no). Never raises."""
        self.route_id, self.route_limit, self.route_usage = None, False, None
        if self.mode == RUN and self.agent.platform == "muse":  # G-0398 (Q-1160): the id Muse made, read from its own event stream
            try:
                self.route_id = muse.session_id(bytes(self.muse_output).decode("utf-8", "replace"))
            except (OSError, ValueError, AttributeError):
                pass
            return
        if not self._route():
            return
        err_text = self._read_err_spool()
        try:
            from umwayi import verdictwhy
            text = bytes(self.muse_output).decode("utf-8", "replace")
            self.route_id = routeplatform.session_id(self.agent.platform, text)
            if self.agent.platform == "bedrock":  # G-0548: the token counts of the Converse reply; a call that printed nothing failed and cost nothing
                self.route_usage = routeplatform.bedrock_usage(text) or ({"input": 0, "output": 0} if not text.strip() else None)
            elif self.agent.platform == "bedrock-aider":  # G-0557: the `Tokens: N sent, M received.` lines of Aider (the upper end of its rounding); no line, no model call, no cost
                sent, received = aiderbedrock.tokens(text)
                self.route_usage = {"input": sent, "output": received} if (sent or received) else ({"input": 0, "output": 0} if not text.strip() else None)  # no Tokens line but some text: the worst case, as for the text route
                self._harness_log = text + "\n" + err_text
            self.route_limit = (routeplatform.limit_hit(self.agent.platform, text)
                                or routeplatform.limit_hit(self.agent.platform, err_text))  # G-0430: a limit message goes to the error stream
            _LAST_ROUTE.clear()
            _LAST_ROUTE.update(limit=bool(self.route_limit), klass=verdictwhy.exit_class(err_text + "\n" + text))
            reply = routeplatform.reply_text(self.agent.platform, text)
            if reply is None and self.agent.platform == "bedrock-aider" and not harnesstest.failure_line(text, err_text):  # G-0557: Aider's own output is the log of the run (scrubbed); none when it holds a credential shape
                reply = aiderbedrock.shown(text, self.agent.workdir)
            if reply is not None:
                sys.stdout.write(reply if reply.endswith("\n") else reply + "\n")
                sys.stdout.flush()
        except (OSError, ValueError, AttributeError):
            pass

    def _read_err_spool(self) -> str:
        """G-0430: the error stream of a route run, read back from its temporary file and written to the standard error it had before
        (so the log is the same). At most ERR_SPOOL_MAX bytes. Never raises; an empty string when there is none."""
        spool, self._err_spool = getattr(self, "_err_spool", None), None
        if spool is None:
            return ""
        try:
            spool.seek(0)
            raw = spool.read(ERR_SPOOL_MAX)
            spool.close()
            text = raw.decode("utf-8", "replace")
            if text:
                sys.stderr.write(text if text.endswith("\n") else text + "\n")
                sys.stderr.flush()
            return text
        except (OSError, ValueError):
            return ""

    def _muse_join(self) -> None:
        """Wait for the Muse drain thread to finish (the pipe closes when the agent exits). Never raises."""
        thread = self._muse_thread
        if thread is not None:
            self._muse_thread = None
            try:
                thread.join(timeout=10.0)
            except (OSError, ValueError, RuntimeError):
                pass

    def _model_gone(self, code: int) -> tuple | None:
        """(model name, fixed line) when a Muse run failed with the model_gone words, else None. Only a nonzero exit
        fires, and only standard output is scanned. The name is the file model, else the name Muse gave, else `default`."""
        if self.mode != RUN or self.agent.platform != "muse" or code == 0:
            return None
        try:
            text = bytes(self.muse_output).decode("utf-8", "replace")
        except (OSError, ValueError):
            return None
        if "does not exist or you lack access" not in text:
            return None
        name = getattr(self.agent, "model", None) or muse.model_gone_name(text) or "default"
        return name, muse.model_gone_line(name)

    def _shares_terminal(self) -> bool:
        """The cli chat and the sign-in get the owner's terminal unchanged: umwayi has no pipe to them."""
        return self.mode == LOGIN or (self.mode == CHAT and self.agent.transport == CLI)

    def _group_alive(self) -> bool:
        try:
            os.killpg(self.proc.pid, 0)
        except ProcessLookupError:
            return False
        except PermissionError:
            return True
        return True

    def _signal_group(self, sig: int) -> None:
        try:
            os.killpg(self.proc.pid, sig)
        except (ProcessLookupError, PermissionError):
            pass

    def _track(self) -> None:
        """Chat: remember every descendant of the agent now running, so it can be stopped even after it is orphaned."""
        if self.proc is not None:
            self.seen.update(_descendants(self.proc.pid))

    def _stop_chat(self) -> None:
        """Chat: SIGTERM to the agent's pid and every descendant seen, SIGKILL after STOP_GRACE. Never umwayi's group."""
        p = self.proc
        if p.poll() is None:
            self._track()
        others = {pid: t for pid, t in self.seen.items() if _same_process(pid, t)}
        if p.returncode is None or others:
            for pid in ([p.pid] if p.returncode is None else []) + list(others):
                _signal_pid(pid, signal.SIGTERM)
            deadline = time.monotonic() + STOP_GRACE
            while time.monotonic() < deadline:
                p.poll()
                if p.returncode is None:
                    self._track()  # it may still start something while it stops
                others = {pid: t for pid, t in self.seen.items() if _same_process(pid, t)}
                if p.returncode is not None and not others:
                    break
                time.sleep(0.05)
            else:
                if p.poll() is None:
                    _signal_pid(p.pid, signal.SIGKILL)
                for pid, t in self.seen.items():
                    if _same_process(pid, t):
                        _signal_pid(pid, signal.SIGKILL)
        try:
            p.wait(timeout=STOP_GRACE)
        except subprocess.TimeoutExpired:
            pass

    def stop_agent(self) -> None:
        """Stop the agent and what it started: SIGTERM, then SIGKILL after STOP_GRACE. Idempotent.

        run: the agent's whole process group. chat: the agent's pid and its descendants (see _stop_chat).
        """
        p = self.proc
        if p is None:
            return
        if self._shares_terminal():
            self._stop_chat()
            return
        if self._claude_acp() or self._opencode():  # the 7b stop (design.md part 8: "the 7b stop")
            self._stop_group_and_seen()
            return
        if self.mode == CHAT and p.stdin is not None:
            # ACP: the end of its input. Not in run mode: the prompt thread may be blocked writing to a full pipe
            # and holds the pipe's lock, so a close here would wait for it; stopping the agent ends that write.
            # Never stdout: the ACP reader may be in it.
            try:
                p.stdin.close()
            except (OSError, ValueError):
                pass
        p.poll()
        if p.returncode is None or self._group_alive():
            self._signal_group(signal.SIGTERM)
            deadline = time.monotonic() + STOP_GRACE
            while time.monotonic() < deadline:
                p.poll()
                if p.returncode is not None and not self._group_alive():
                    break
                time.sleep(0.05)
            else:
                self._signal_group(signal.SIGKILL)
        try:
            p.wait(timeout=STOP_GRACE)
        except subprocess.TimeoutExpired:
            pass
        self._muse_join()  # a Muse run: its drain thread ends with the pipe

    def _stop_group_and_seen(self) -> None:
        """Claude Code ACP chat (10.R11.11) and OpenCode chat (10.R13, item 8): close its stdin, then SIGTERM its process group and every descendant
        seen in /proc, SIGKILL after STOP_GRACE. Background commands outlive session/cancel and may leave the group."""
        p = self.proc
        if p.stdin is not None:
            try:
                p.stdin.close()
            except (OSError, ValueError):
                pass
        if p.poll() is None:
            self._track()

        def others() -> dict:
            return {pid: t for pid, t in self.seen.items() if _same_process(pid, t)}

        if p.returncode is None or self._group_alive() or others():
            signalled = set()
            self._signal_group(signal.SIGTERM)  # once: a program may start its cleanup again on every SIGTERM
            deadline = time.monotonic() + STOP_GRACE
            while True:
                for pid in set(others()) - signalled:  # each seen descendant once, also those seen while stopping
                    _signal_pid(pid, signal.SIGTERM)
                    signalled.add(pid)
                p.poll()
                if p.returncode is None:
                    self._track()  # it may still start something while it stops
                if p.returncode is not None and not self._group_alive() and not others():
                    break
                if time.monotonic() >= deadline:
                    self._signal_group(signal.SIGKILL)
                    for pid in others():
                        _signal_pid(pid, signal.SIGKILL)
                    break
                time.sleep(0.05)
        try:
            p.wait(timeout=STOP_GRACE)
        except subprocess.TimeoutExpired:
            pass

    def _tick(self):
        """One watcher pass. None, or why the agent must stop now: ("kill", state), ("logbook", e), ("timeout",)."""
        if self._shares_terminal() or self._claude_acp():
            self._track()
        st = kill.state(self.root)
        if kill.stopped(st):
            return ("kill", st)
        try:
            watch = getattr(self, "_log_watch", None)
            if watch is None:
                watch = self._log_watch = logbook.WritableWatch()
            watch.check(self.root, self.clock())  # scan 6: a busy lock is passed over a few times; anything else stops
        except UmwayiError as e:
            return ("logbook", e)
        token = self._budget_tick()
        if token is not None:
            return token
        if self.mode == RUN and self.agent.platform == "bedrock-aider":  # G-0714c (E40-02, E40-08): the same refused body twice ends the call
            seen = proxyaccess.run_refused(os.environ, (getattr(self, "budget", None) or {}).get("run"))
            if seen is not None and seen[1] >= SAME_BODY_REFUSALS:
                return ("proxy_body", seen)
        limit = LOGIN_TIMEOUT if self.mode == LOGIN else self.agent.timeout_minutes * SECONDS_PER_MINUTE
        if time.monotonic() >= self.started + limit:
            return ("timeout",)
        return None

    def _tick_stop(self, token) -> Result:
        """Stop the agent for what _tick found, write the entry, give the exit code."""
        a = self.agent
        self.stop_agent()
        whom = f"the login for agent {a.name}" if self.mode == LOGIN else f"agent {a.name}"
        not_logged = LOGIN_NOT_LOGGED if self.mode == LOGIN else NOT_LOGGED
        if token[0] == "kill":
            st = token[1]
            why = self.log(f"The kill switch stopped {whom}", f"kill switch: {st}, checked every second", not_logged)
            return self.result(3, [rules.ASK, "Rule: (none)", f"Reason: {kill.reason(st)}",
                                   f"The kill switch stopped {whom} (exit 3)."], why)
        if token[0] == "logbook":
            return Result(2, [f"The logbook can no longer be written ({str(token[1]).rstrip('. ')}), so {whom} "
                              "was stopped: its checks could not be recorded (exit 2). Nothing was logged."])
        if token[0] == "budget":  # B.R1.9: the measured cost passed the per-run cap; stopped like the timeout
            cap = units.uu(self.budget["micros"])
            why = self.log(f"Agent {a.name} was stopped: it passed its budget of {cap} UU for one run",
                           "the agent's own report was checked every second against "
                           + (f"the cap of this run (--cap-uu {self.options.cap_uu})" if self.options.cap_uu is not None
                              else "limits.per_run"), NOT_LOGGED)
            return self.result(3, [f"Agent {a.name} was stopped: it passed its budget of {cap} UU for one run "
                                   "(exit 3)."], why)
        if token[0] == "telemetry":  # B.R2: a report umwayi will not count; the run is settled at the full reservation
            why = self.log(f"Agent {a.name} was stopped: its telemetry report was not valid ({token[1]})",
                           "the receiver refused to count a report of the agent's own", NOT_LOGGED)
            return self.result(2, [f"Agent {a.name} was stopped: its telemetry report was not valid ({token[1]}), so "
                                   "its run is settled at the full reservation (exit 2)."], why)
        if token[0] == "proxy_body":  # G-0714c: Aider sent the same body again after a 413; the proxy refuses it every time, so the run ends at the second refusal
            got, times, cap = token[1]
            line = SAME_BODY_LINE % (got, cap, times)
            why = self.log(f"Agent {a.name} was stopped: {line}", "the proxy's refusal count of this run word was read every second", NOT_LOGGED)
            return self.result(2, [f"{line} Agent {a.name} was stopped (exit 2).", f"Bedrock proxy refused body: status 413, {got} bytes, limit {cap} bytes"], why)
        if token[0] == "billing":  # 10.R12.8: the adapter said a subscription no longer pays
            why = self.log(f"Agent {a.name} was stopped: the Claude Code login changed and a subscription no longer "
                           "pays", "the adapter's _auth/status_update named another payer; the adapter and every "
                           "seen descendant were stopped", NOT_LOGGED)
            return self.result(2, [f"The Claude Code login changed and a subscription no longer pays, so agent "
                                   f"{a.name} was stopped (exit 2)."], why)
        if self.mode == LOGIN:
            minutes = f"{LOGIN_TIMEOUT / 60:g} min"
            why = self.log(f"The login for agent {a.name} was stopped after its limit of {minutes}",
                           "the fixed limit of a sign-in was reached", not_logged)
            return self.result(2, [f"The login for agent {a.name} was stopped after its limit of {minutes} (exit 2)."],
                               why)
        why = self.log(f"Agent {a.name} stopped after its timeout of {a.timeout_minutes} min",
                       "the timeout from agents.yaml was reached", NOT_LOGGED)
        return self.result(2, [f"Agent {a.name} was stopped after its timeout of {a.timeout_minutes} min (exit 2)."],
                           why)

    def _watch(self) -> Result:
        if self.mode == CHAT and self.agent.transport == ACP:
            return self._acp_chat()
        if self._opencode():  # W9.13: one prompt over ACP, the message text on standard output
            return self._acp_run()
        while True:
            try:
                code = self.proc.wait(timeout=WATCH_INTERVAL)
                break
            except subprocess.TimeoutExpired:
                pass
            token = self._tick()
            if token is not None:
                return self._tick_stop(token)
        self._muse_join()  # a Muse run: every output byte is on the terminal before the end is logged
        self._route_finish()  # G-0387: a route run: the reply is written now, the session id and the limit word are kept
        return self._end(code)

    # ------------------------------------------------------------ the sign-in (part 7c-2, 10.R12.9)

    def _ok_text(self, plan: str | None) -> str:
        if self.agent.platform != "claude-code":
            return "Kiro login OK"
        return "Claude token OK (owner token)" if plan == TOKEN_LOGIN_PLAN else f"Claude subscription OK (plan: {plan})"

    def _login(self, gate: Gate, decision) -> Result:
        """`umwayi agent login`: the checks before the login check must pass; then the login check decides whether
        a sign-in is needed at all; then the sign-in on the owner's terminal, watched like a cli chat."""
        a = self.agent
        lines = [f"{'ok' if c.ok else ('no' if c.ok is False else 'not run')}: {c.name}: {c.detail}"
                 for c in gate.checks]
        login = next((c for c in gate.checks if c.name == "login"), None)
        if login is None or not all(c.ok for c in gate.checks if c.name != "login"):
            why = self.log(f"Refused login for agent {a.name}: not gated ({gate.reason()})",
                           "the kill switch, the rules (Yes), the run lock, then the gate checks before the login",
                           "Nothing was started.")
            return self.result(2, lines + [f"Refused: the login for agent {a.name} cannot be started (exit 2). "
                                           "Nothing was started."], why)
        if login.ok:
            ok = self._ok_text(gate.plan)
            why = self.log(f"Login for agent {a.name} not needed: {ok}", "the login check passed before any sign-in",
                           "Nothing was started.")
            return self.result(0, [f"{ok}. Nothing was started."], why)
        self.gate = gate
        argv, _ = build_argv(a, LOGIN, gate.command_path, self.root, python_path())
        how = "claude.ai" if a.platform == "claude-code" else "kiro-cli login"
        why = self.log(f"Started login for agent {a.name} ({how})",
                       f"rule {decision.rule_id or '(none)'} gave Yes for agent_login; the run lock is held; every gate "
                       f"check before the login passed; the login check found: {login.detail}", LOGIN_NOT_LOGGED)
        if why is not None:
            return self.result(2, [f"The logbook could not record the start of the login for agent {a.name}, so "
                                   "nothing is started (exit 2)."], why)
        try:
            self._start(argv, a.workdir, None)
        except OSError:
            why = self.log(f"The login for agent {a.name} could not start", "the program could not be started",
                           "Nothing ran.")
            return self.result(2, [f"The login for agent {a.name} could not be started (exit 2)."], why)
        return self._watch()

    def _login_end(self, code: int) -> Result:
        """The sign-in exited, whatever its code: the login check runs again with the agent's start environment."""
        a, gate = self.agent, Gate()
        done = _recorder(gate, ["login"])
        if a.platform == "claude-code":
            node = self.gate.command_path
            _login_gate(probe_argv(node, claude_acp_path(CLAUDE_ACP_ADAPTER), "login"), a.workdir,
                        child_env(os.environ), gate, done, a.token_env is not None)
        else:
            _kiro_login_gate(self.gate.command_path, a.workdir, kiro_env(os.environ), done)
        check = gate.checks[0]
        if check.ok:
            ok = self._ok_text(gate.plan)
            short = ("Kiro login OK" if a.platform != "claude-code" else "token OK (owner token)"
                     if gate.plan == TOKEN_LOGIN_PLAN else f"subscription OK (plan: {gate.plan})")
            why = self.log(f"Login for agent {a.name} ended: {short}",
                           f"the login exited {_exit_text(code)}; then the login check passed", LOGIN_NOT_LOGGED)
            return self.result(0, [f"{ok}."], why)
        why = self.log(f"Login for agent {a.name} ended: not gated (login: {check.detail})",
                       f"the login exited {_exit_text(code)}; then the login check failed", LOGIN_NOT_LOGGED)
        return self.result(2, [f"Refused: login: {check.detail} (exit 2)."], why)

    # ------------------------------------------------------------ ACP chat (part 6)

    def _permission(self, tool_call: dict) -> str:
        """An ACP permission request, asked of the rules like `umwayi check` (one logbook entry).

        The action never holds the agent-written title. While the kill switch is on (or unknown) the
        answer is No. A check that could not be logged, or any error, is a reject.
        """
        action = permission_action(self.agent.name, tool_call, self.agent.platform)
        try:
            st = kill.state(self.root)
            stop = kill.reason(st) if kill.stopped(st) else None
            decision, logged = rules.check_and_log(json.dumps(action), self.root / "rules.yaml", self.root,
                                                   self.clock(), kill_state=st, stop_reason=stop)
        except Exception:
            return acp.REJECT
        if not logged:
            return acp.REJECT
        verdict = permission_verdict(decision.answer)
        if verdict == acp.ALLOW and self.agent.platform == "opencode" and not _has_tool_name(tool_call):
            return acp.ASK  # 10.R13.9: OpenCode had no tool for the request, so no rule is trusted to say Yes
        return verdict

    def _acp_chat(self) -> Result:
        a = self.agent
        claude = self._claude_acp()  # Kiro: no _meta, no waiting, no session/set_mode
        opencode = self._opencode()  # OpenCode: no _meta, waits for the canary, checks the model, no set_mode
        chat = acp.Chat(self.proc, out=self.out or sys.stdout, owner=_owner_input(), workdir=a.workdir,
                        permission=self._permission, tick=self._tick, queue_lines=self._queue_lines,
                        client_version=__version__, tick_interval=WATCH_INTERVAL,
                        session_meta=self.meta if claude else None, gate_ready=(self._gate_ready if claude else self._opencode_ready if opencode else None),
                        set_mode=CLAUDE_ACP_MODE if claude else None, on_auth=_billing_watch if claude else None,
                        expect_model=a.model if opencode else None, sign_in=OPENCODE_SIGN_IN if opencode else None)
        # Ctrl-C belongs to umwayi here (the agent is in its own session): it cancels the turn, never kills umwayi
        self._old_sigint = signal.signal(signal.SIGINT, lambda _s, _f: chat.interrupt())
        outcome = chat.run()
        if outcome[0] == "stopped":
            return self._tick_stop(outcome[1])
        if outcome[0] == "failed":
            self.stop_agent()
            if outcome[1] == acp.GATE_NOT_CONFIRMED:
                why = self.log(f"Refused agent {a.name}: {outcome[1]}", "the canary did not run in the session "
                               f"within {acp.GATE_WAIT:.0f} s of session/new; the agent was stopped",
                               "No prompt was sent.")
            else:
                why = self.log(f"ACP chat with agent {a.name} ended: {outcome[1]}", "the agent was stopped", NOT_LOGGED)
            return self.result(2, sessionfacts.with_words(sessionfacts.with_facts(outcome[2], a.workdir), getattr(chat, "last_error", None), a.workdir), why)
        # the owner ended it (:quit or the end of input): the agent gets the end of its stdin and should exit
        if claude or opencode:
            self._track()  # what it started, before its exit orphans it
        self._end_line(chat)
        try:
            self.proc.stdin.close()
        except (OSError, ValueError):
            pass
        try:
            code = self.proc.wait(timeout=STOP_GRACE)
        except subprocess.TimeoutExpired:
            self.stop_agent()
            why = self.log(f"Agent {a.name} did not exit within {STOP_GRACE:.0f} s after the chat ended",
                           "the agent was stopped (SIGTERM, then SIGKILL after 10 s)", NOT_LOGGED)
            return self.result(2, [f"Agent {a.name} did not exit after the chat ended, so it was stopped (exit 2)."],
                               why)
        return self._end(code)

    def _acp_run(self) -> Result:
        """W9.13: one non-interactive turn of an OpenCode agent. The same start as the chat (the allow-listed environment,
        the inline config, the plugin's canary, the model compared), then one `session/prompt` with the role's prompt, the
        agent's message text on standard output, and the end at the first answer. The process is then stopped as after a
        chat. No second prompt, no retry; an Ask me first is rejected."""
        a = self.agent
        load = opencodesession.saved_id(self.root, a.name, a.workdir)  # G-0450: the session of the last run, loaded again when the agent has its database
        out = self.out or sys.stdout
        if self.mode == RUN and a.platform == "opencode" and a.provider == BEDROCK_OPENCODE:  # G-0557: the run log is kept for the credential scan of `_end`
            out = self._log_tee = harnesstest.LogTee(out)
        run = acp.Run(self.proc, out=out, workdir=a.workdir, permission=self._permission, tick=self._tick,
                      client_version=__version__, prompt=self.prompt, tick_interval=WATCH_INTERVAL,
                      gate_ready=self._opencode_ready, expect_model=a.model, sign_in=OPENCODE_SIGN_IN, load_id=load)
        outcome = run.run()
        if getattr(run, "sid", None):
            opencodesession.save_id(self.root, a.name, run.sid, a.workdir)
        if outcome[0] == "stopped":
            return self._tick_stop(outcome[1])
        if outcome[0] == "failed":
            self.stop_agent()
            if outcome[1] == acp.GATE_NOT_CONFIRMED:
                why = self.log(f"Refused agent {a.name}: {outcome[1]}", "the canary did not run in the session "
                               f"within {acp.GATE_WAIT:.0f} s of session/new; the agent was stopped",
                               "No prompt was sent.")
            else:
                outcome = (outcome[0], outcome[1], list(getattr(run, "catalog_notes", [])) + list(getattr(run, "catalog_facts", [])) + list(outcome[2]))  # G-0438: the retry lines first; G-0446: the numbers
                self.model_used_up = outcome[1] == acp.MODEL_USED_UP  # `run_agent` then takes the agent's next model
                why = self.log(f"ACP run of agent {a.name} ended: {outcome[1]}"
                               + (f" (model {a.model})" if self.model_used_up else ""), "the agent was stopped", NOT_LOGGED)
            return self.result(2, sessionfacts.with_words(sessionfacts.with_facts(outcome[2], a.workdir), getattr(run, "last_error", None), a.workdir), why)
        self._track()  # what it started, before its exit orphans it
        if a.provider == BEDROCK_OPENCODE and getattr(run, "usage", None):  # G-0557: measured tokens of the answer, priced at the model rates in `_settle`
            self.route_usage = {"input": run.usage[0], "output": run.usage[1]}
        for note in getattr(run, "catalog_notes", []):  # G-0438: the retry lines of a catalog that was not ready; not on stdout, which is the answer
            print(note, file=sys.stderr)
        self._end_line(run)
        try:
            self.proc.stdin.close()
        except (OSError, ValueError):
            pass
        try:
            code = self.proc.wait(timeout=STOP_GRACE)
        except subprocess.TimeoutExpired:
            self.stop_agent()
            why = self.log(f"Agent {a.name} did not exit within {STOP_GRACE:.0f} s after its prompt was answered",
                           "the agent was stopped (SIGTERM, then SIGKILL after 10 s)", NOT_LOGGED)
            return self.result(2, [f"Agent {a.name} did not exit after the run ended, so it was stopped (exit 2)."], why)
        return self._end(code)

    def _harness_leak(self) -> str | None:
        """G-0557: the fixed failure line when the log of a Bedrock harness run (OpenCode: the message stream; Aider: its output and error stream) holds a
        credential shaped string, else None. Never carries the value. Other runs have no such log and give None."""
        if self.mode != RUN:
            return None
        tee = getattr(self, "_log_tee", None)
        logs = [tee.text()] if tee is not None else []
        logs.append(getattr(self, "_harness_log", "") or "")
        if self.agent.platform == "opencode" and getattr(self, "_err_spool", None) is not None:  # G-0565: the stderr of the OpenCode run, read back and passed on to the old place, is scanned too
            logs.append(self._read_err_spool())
        return harnesstest.failure_line(*logs)

    def _git_restore(self, path: str, restore: bool = True) -> bool:
        """G-0565, G-0570: the git seam of `aiderbedrock.revert_outside`. `restore` False: True when git tracks the file (`git ls-files --error-unmatch`).
        `restore` True: `git checkout -- FILE` in the folder of the file; True when git put it back (it fails for an untracked file). Never raises."""
        folder, name = os.path.dirname(path), os.path.basename(path)
        argv = ["git", "-C", folder, "checkout", "--", name] if restore else ["git", "-C", folder, "ls-files", "--error-unmatch", "--", name]
        try:
            done = subprocess.run(argv, stdin=subprocess.DEVNULL, capture_output=True, timeout=30, check=False,
                                  shell=False, env={"PATH": os.environ.get("PATH", ""), "GIT_TERMINAL_PROMPT": "0"})
            return done.returncode == 0
        except (OSError, subprocess.SubprocessError):
            return False

    def _outside_failure(self):
        """G-0565: for an Aider run that printed an edit outside the worktree: revert it, say the fixed line, and return the failure line; else None."""
        snap = getattr(self, "_aider_snap", None)
        if self.mode != RUN or self.agent.platform != "bedrock-aider" or snap is None:
            return None
        failure, line = aiderbedrock.check_outside(snap, getattr(self, "_harness_log", "") or "", self.agent.workdir, self._git_restore)
        if failure is not None:
            print(line, file=sys.stderr)
        return failure

    def _end_line(self, run) -> None:
        """G-0256: the agent's last line gets its line end, so umwayi's own line starts a new one. A reader of a tagged last
        line (a result, a verdict) then sees it whole. Seen with a real OpenCode run on 2026-12-12."""
        if getattr(run, "mid_line", False):
            stream = self.out or sys.stdout
            try:
                stream.write("\n")
                stream.flush()
            except (OSError, ValueError):
                pass

    def _end(self, code: int) -> Result:
        if self.mode == LOGIN:
            return self._login_end(code)
        a = self.agent
        seconds = round(time.monotonic() - self.started)
        self.fast_end = (code, seconds)  # Q-1278: read by _settle
        leak = self._harness_leak()
        if leak is not None:  # G-0557: a credential shaped string in the run log fails the run, whatever the exit code was
            why = self.log(f"Agent {a.name} ended: credential_in_log after {seconds} s", "the log of the run held a credential shaped string; the value is not logged",
                           NOT_LOGGED)
            return self.result(2, [leak + " (exit 2)."], why)
        outside = self._outside_failure()
        if outside is not None:  # G-0565: an edit outside the worktree is reverted and fails the run, whatever the exit code was
            why = self.log(f"Agent {a.name} ended: outside_edit after {seconds} s", "Aider wrote outside the worktree; the change was reverted where it could be", NOT_LOGGED)
            return self.result(2, [outside + " (exit 2)."], why)
        gone = self._model_gone(code)
        self.model_gone_name = gone[0] if gone is not None else None
        if gone is None and self.mode == RUN and a.platform == "muse" and code != 0:  # G-0449: Muse's usage limit signal: its credits used up
            try:
                self.model_used_up = muse.no_credits(bytes(self.muse_output).decode("utf-8", "replace"))
            except (OSError, ValueError):
                self.model_used_up = False
        if gone is not None:
            name, line = gone
            why = self.log(f"Agent {a.name} ended: model_gone (model {name}) after {seconds} s",
                           "the agent ran with every tool call checked by the layer 9 hook", NOT_LOGGED)
            if why is not None:
                return self.result(2, [f"Agent {a.name} exited {_exit_text(code)}, but the end could not be logged "
                                       "(exit 2).", line], why)
            return Result(2, [f"Agent {a.name} exited {_exit_text(code)} (exit 2).", line])
        why = self.log_end(f"Agent {a.name} exited {_exit_text(code)} after {seconds} s",
                           "the agent ran with every tool call checked by the layer 9 hook", NOT_LOGGED)
        if why is not None:
            return self.result(2, [f"Agent {a.name} exited {_exit_text(code)}, but the end could not be logged "
                                   "(exit 2)."], why)
        if code != 0:
            return Result(2, [f"Agent {a.name} exited {_exit_text(code)} (exit 2)."])
        return Result(0, [f"Agent {a.name} finished (exit 0) after {seconds} s."])


_PLAIN_KIND = re.compile(r"^[a-z][a-z0-9_]{0,39}$")
_PLAIN_TOOL = re.compile(r"^[A-Za-z][A-Za-z0-9_-]{0,39}$")


def permission_action(agent_name: str, tool_call, platform: str) -> dict:
    """The action for an ACP permission request. kind and tool only when they are short plain words.

    platform is the agent's (kiro or claude-code). The title is written by the agent (ACP says not
    to approve on it), so it is never in the action.
    """
    if platform not in PLATFORMS:
        raise UsageError("agent: unknown platform")
    action = {"type": "acp_permission", "agent": agent_name, "platform": platform}
    if isinstance(tool_call, dict):
        kind, tool = tool_call.get("kind"), tool_call.get("name")
        if isinstance(kind, str) and _PLAIN_KIND.match(kind):
            action["kind"] = kind
        if isinstance(tool, str) and _PLAIN_TOOL.match(tool):
            action["tool"] = tool
    return action


def _has_tool_name(tool_call) -> bool:
    """True if the permission request names its tool (a non-empty text `name`)."""
    return isinstance(tool_call, dict) and isinstance(tool_call.get("name"), str) and bool(tool_call["name"])


def permission_verdict(answer) -> str:
    """Yes is allow, Ask me first is ask the owner, No and anything else are reject."""
    if answer == rules.YES:
        return acp.ALLOW
    if answer == rules.ASK:
        return acp.ASK
    return acp.REJECT


def _billing_watch(kind: str):
    """A Claude Code ACP chat goes on only while the adapter says a subscription pays (10.R12.8, kind "account")."""
    return None if kind == "account" else ("billing",)


def _owner_input():
    """The owner's input: the file descriptor of stdin, read raw by umwayi.acp."""
    return sys.stdin.fileno()


def _opencode_run_options(agent: Agent, model, effort) -> None:
    """W9.13 (R9): an OpenCode run takes no effort, and a model only if it is the agent's own. A usage error (64), before
    the kill switch, the rules or the logbook, so nothing is written and nothing is started."""
    if agent.platform != "opencode":
        return
    if effort is not None:
        raise UsageError("agent run: --effort is not offered for an OpenCode agent. Nothing was started.")
    if model is not None and model != agent.model:
        raise UsageError("agent run: an OpenCode agent runs the model of agents.yaml; --model must be that model or left out. "
                         "Nothing was started.")


def _opencode_chat_only(agent: Agent, command: str) -> None:
    """`agent login` is never offered for OpenCode (10.R13.1; `agent run` is, since W9.13): a usage error (64), before the
    kill switch, the rules or the logbook, so nothing is written and nothing is started."""
    if agent.platform == "opencode":
        raise UsageError(f"{command}: only 'umwayi agent chat' is offered for OpenCode agents. Nothing was started.")


def chat_agent(root, name: str, clock, given: str | None = None, out=None) -> Result:
    """`umwayi agent chat NAME`: the same steps as run, then the owner's terminal (transport cli, part 5)
    or umwayi's own ACP client (transport acp: part 6 for Kiro, part 7 for Claude Code through the pinned
    adapter, with the inline settings and the canary)."""
    root = _root(root)
    agent = find(load(root, given), name)
    if agent.platform not in PLATFORMS:
        raise UsageError("agent: unknown platform. Nothing was started.")
    if agent.transport == ACP and agent.platform not in ("kiro", "claude-code", "opencode"):
        raise UsageError("agent: ACP chat is only for platforms kiro, claude-code and opencode. Nothing was started.")
    return _Run(root, agent, None, clock, mode=CHAT, out=out).go()


def login_agent(root, name: str, clock, given: str | None = None) -> Result:
    """`umwayi agent login NAME` (10.R12.9, 10.R12.13): the claude.ai sign-in of a Claude Code ACP agent, or
    `kiro-cli login` for a Kiro agent, on the owner's terminal; then the login check. 0, 2, 3 or 64."""
    root = _root(root)
    agent = find(load(root, given), name)
    _opencode_chat_only(agent, "agent login")
    if not can_login(agent):
        raise UsageError(LOGIN_ONLY)
    return _Run(root, agent, None, clock, mode=LOGIN).go()


class _NoRun:
    """The run object of a start that did not happen (a busy helper and no other free): the loops below read these two."""
    model_gone_name = None
    model_used_up = False


def run_agent(root, name: str, prompt: str, clock, given: str | None = None, cap_uu: str | None = None,
              model: str | None = None, effort: str | None = None, workdir: str | None = None,
              scope_file: str | None = None, task_id: str | None = None, bounded: bool = False) -> Result:
    """`umwayi agent run NAME`, for Claude Code (part 3) and Kiro (part 4). The same steps for both.

    scope_file (W9.16) is the scope file of a goal task: a Claude Code run only; its hook then answers No to a file write outside it.
    task_id (try 7) names the goal task of the run: with `session: true` the argv carries its stable id.

    bounded (G-0338) is for a context update only: a busy helper is never waited for and the role never goes to another helper, the
    run is not started (exit 2, one line).

    cap_uu, model and effort (W9.6) are the text of the options; none given means the run is as it was before.
    workdir (W9.6b) is a worktree umwayi made; the helper then works in it in place of the workdir of agents.yaml."""
    root = _root(root)
    agent = find(load(root, given), name)
    own_dir = agent.workdir  # G-0454: the agent's own folder, before a goal worktree replaces it
    _opencode_run_options(agent, model, effort)
    if agent.platform == "opencode":
        model = None  # the agent's own model is the one in the inline config; nothing is passed on the command line
    if agent.platform not in PLATFORMS:
        raise UsageError("agent: unknown platform. Nothing was started.")
    if not clienable.agent_is_on(agent.platform, None, agent.provider):  # G-0554: an OpenCode row on Bedrock asks its own switch. G-0427 (owner): the CLI of this agent is switched off; refused like a used-up model (exit 2), not a fault of the agent
        return Result(2, [clienable.off_line(agent.name, agent.platform, agent.provider)])
    prompt = check_prompt(prompt, agent.platform)
    options = check_options(agent, cap_uu, model, effort)  # the checks run as they always did; the pin comes after them
    if agent.platform in PINNED_MODEL and os.environ.get(PIN_ENV, "").strip() == "1":  # G-0451/G-0452: the agent's own pin, whatever the task or the approval names
        if agent.platform == "muse" and model is not None:
            raise UsageError("agent: Muse takes no login or model option here. Nothing was started.")
        options = RunOptions(options.cap_uu, None, None)
        agent = replace(agent, model=agent.model or PINNED_MODEL[agent.platform], effort=agent.effort or PINNED_EFFORT)
    if scope_file is not None:
        if agent.platform != "claude-code" or workdir is None:
            raise UsageError("agent: --scope-file is for a Claude Code run in a goal worktree (--workdir). Nothing was started.")
        if not os.path.isabs(scope_file) or not os.path.isfile(scope_file):
            raise UsageError("agent: --scope-file must be the absolute path of a file. Nothing was started.")
    agent = with_workdir(root, agent, workdir)
    if options.cap_uu is not None:  # above limits.per_run is 64, before the kill switch, the rules or the logbook
        try:
            problem = budget.cap_problem(units.load(root, clock()), options.cap_uu)
        except ConfigError:
            problem = None  # an invalid units.yaml is refused (64, one entry) by the run itself
        if problem is not None:
            raise UsageError(f"agent: {problem}. Nothing was started.")
    if agent.platform in BEDROCK_PLATFORMS and agent.model is None and agent.models:  # G-0557: the Aider route too. G-0548: Bedrock has no default model: the first id of the row is the first candidate, the others follow on a usage limit
        agent = replace(agent, model=agent.models[0], models=tuple(agent.models[1:]))
    route_turn = agent.platform in routeplatform.MODEL_PLATFORMS and bool(agent.models)  # G-0444: a route CLI with further model words
    muse_turn = agent.platform == "muse" and bool(agent.models) and not agent.fallback_models  # G-0449: further Muse models, only on a usage limit
    turn_base = replace(agent, model=agent.model or ROUTE_DEFAULT_MODEL) if route_turn else (replace(agent, model=agent.model or MUSE_FIRST_MODEL) if muse_turn else agent)  # its own default model is the first candidate
    if (agent.platform == "opencode" or route_turn or muse_turn) and modelturn.all_used_up(root, turn_base, str(clock())[:10]):
        return Result(2, [f"Agent {agent.name}: every model is used up until {limitwindows.back_text(modelturn.back_at(root, turn_base, str(clock())[:10]) or time.time() + limitwindows.DEFAULT_S)}. Nothing was started. (exit 2)"])

    def start(a, text, wait_s, opts=None):
        """One start of agent `a`, holding the lock of its helper's one session. (run, result), or None when that helper is
        busy (another role holds its session): nothing was started then."""
        with helpersession.use(root, a.name, a.platform, session=getattr(a, "session", None), wait_s=wait_s) as sess:
            if sess is not None and sess.made_elsewhere(a.workdir, own_dir):  # G-0398 (Q-1156): a Muse session made in the probe folder cannot resume here; G-0454: nor in another folder (a goal worktree)
                sess.create_here(foreign=sess.record is not None and (sess.record or {}).get("cwd") != "probe")
            if sess is not None and sess.busy:
                if getattr(sess, "fault", False):  # the lock file could not be opened: no run, no redirect, no wait (G-0328)
                    if not kill.stopped(kill.state(root)):
                        return _NoRun(), Result(2, [helpersession.LINE_LOCK_FAULT + " (exit 2)"])
                    sess = None  # the kill switch is on or unknown: the run refuses this start itself (exit 3), nothing is started
                else:
                    return None
            # The orientation (umwayi/orient.py): the overall context and the code map, ahead of the first prompt of a new session
            # (a short one at every start where nothing remembers). No extra model call. A fault leaves the prompt as it was.
            base = prompt if text is None else text
            given_text, oline, osize, omode = orient.for_start(root, a, sess, base, build_map=codemap.build)
            # G-0398 (Q-1160): Claude Code prints no id in a plain run, so a first turn names the session files before it and after it
            claude_home = Path(os.environ.get("HOME") or Path.home())
            claude_before = (helpersession.claude_session_names(claude_home)
                             if sess is not None and a.platform == "claude-code" and not sess.resume and not sess.busy else None)
            run = _Run(root, a, given_text, clock, options=opts or options,
                       worktree=None if workdir is None else os.path.basename(a.workdir), scope_file=scope_file,
                       task_id=task_id, session=sess)
            began_at = time.time()
            result = run.go()
            if getattr(run, "started", None) is not None:  # G-0546: one real model run of this helper, for the headroom draw (never a refused start)
                headroom.note_run(root, a.platform, began_at)
            try:  # G-0450: one fixed fact in the agent's ledger (an exit word and the day), for a helper whose own session is lost; never for a run that was refused
                if getattr(run, "started", None) is not None:
                    sessionledger.note(root, a.name, "agent", "run exit %d" % int(result.code), day=str(clock())[:10])
            except Exception:  # noqa: BLE001
                pass
            try:  # G-0449: a usage limit in any role writes the at-limit record that every draw reads (an agent with `models:` turns instead)
                limit_text = "\n".join(str(x) for x in result.lines[-20:])
                named = usagepause.seen(limit_text) if a.platform == "claude-code" else None
                if named:  # `usage limit reached|EPOCH`: the return time that Claude Code names, in words `limitwindows.parse_reset` reads
                    limit_text += "\nreset at %d" % named
                if result.code != 0 and not a.models and (getattr(run, "model_used_up", False) is True
                                                           or (a.platform in routeplatform.declared() and _LAST_ROUTE.get("klass") == "usage_limit")
                                                           or claude_limit(a.platform, limit_text)):  # G-0532: Claude Code too
                    modelturn.note_usage_limit(root, a.name, str(clock())[:10], platform=a.platform, text=limit_text)
                    if a.platform == "claude-code":  # one login serves every Claude Code agent: the helper is out, not only this name
                        modelturn.note_helper_limit(root, a.platform, text=limit_text)
                    result = Result(result.code, list(result.lines) + [limit_line(a.name, limit_text)])  # G-0531: the goal loop reads this fixed line
            except Exception:  # noqa: BLE001  a record that cannot be written never changes a run
                pass
            if sess is not None:
                # A run that was refused or asked (2, 3, 64) before any program started made no session: write nothing down
                # and say nothing about it, or the next start would look for a session that never existed.
                began = result.code not in (2, 3, 64) or getattr(run, "started", None) is not None
                if began:
                    # G-0387: the id a route CLI printed, kept for its next resume. G-0398 (Q-1160): Muse and Claude Code too, the id the CLI made
                    made_id = getattr(run, "route_id", None)
                    if made_id is None and claude_before is not None:
                        made_id = helpersession.new_claude_id(claude_before, claude_home)
                    if a.platform == "codex" and getattr(a, "writes", False) is True:
                        made_id = None  # a builder thread has a write sandbox: a reader never resumes it
                    sess.note_start(cli_id=made_id, cwd="agent" if a.platform == "muse" else None, folder=a.workdir)  # G-0398 (Q-1156): a Muse agent run always works in its own workdir
                    if made_id is None and a.platform in helpersession.OWN_ID_PLATFORMS and not sess.resume and result.code == 0:
                        result = Result(result.code, [helpersession.LINE_NO_ID % a.name] + list(result.lines))
                    if omode in ("full", "refresh"):  # G-0382: a refresh is recorded too, with the hashes of what was given
                        sess.note_oriented(osize)
                    if sess.line is not None:
                        result = Result(result.code, [sess.line] + list(result.lines))
            if oline is not None:
                result = Result(result.code, [oline] + list(result.lines))
            # G-0364: one fixed line on what this start did about its session and orientation (names and a size only), for a start
            # that really began: a run refused before any program started (2, 3, 64) says nothing about a session.
            if (sess is not None or omode is not None) and (result.code not in (2, 3, 64) or getattr(run, "started", None) is not None):
                sline = helpersession.start_line(a.name, sess, omode, osize)
                if sline is not None:
                    result = Result(result.code, [sline] + list(result.lines))
        return run, result

    def once(a, text=None):
        # One session per helper and project for every role (the owner, 2026-12-18): the lock of the helper's session is held
        # for the run. A busy helper (another role holds its session) is never given a second session: with seats on, the role
        # goes to the next free helper of the row; if none is free it waits for the lock, bounded, then the run is not started.
        got = start(a, text, 0)
        if got is not None:
            return got
        if bounded:
            return _NoRun(), Result(2, [helpersession.LINE_SKIPPED + " (exit 2)"])
        if os.environ.get(helpersession.ENV_SEATS) == "1":
            try:
                names = helpersession.redirect_names(root, load(root, given), a, int(time.time()))
            except (UmwayiError, OSError, ValueError):
                names = []
            for name in names:
                other = with_workdir(root, find(load(root, given), name), workdir)
                if not clienable.agent_is_on(other.platform, None, other.provider):
                    continue  # G-0717y (E44-05, e2e44: a redirect started u-muse-build while the Muse CLI was switched off, and the ledger named it): a switched off CLI is never a redirect target
                # the model and effort of the packet belong to the first helper: the other one runs with its own
                got = start(other, text, 0, RunOptions(cap_uu=options.cap_uu))
                if got is not None:
                    run, result = got
                    return run, Result(result.code, [helpersession.LINE_REDIRECT % (a.name, other.name)] + list(result.lines))
        got = start(a, text, helpersession.WAIT_S)
        if got is not None:
            return got
        return _NoRun(), Result(2, [helpersession.LINE_SKIPPED + " (exit 2)"])

    if agent.platform == "muse" and agent.fallback_models:
        # Try 7, Opt-2: a run whose model is gone is done again with the next fallback model, up to the list length.
        # The retry is one more start inside this same run, never a fix try: the caller records one fix try per
        # `agent run` at most, whatever happened inside it.
        lines, using = [], agent
        while True:
            run, result = once(using)
            gone = run.model_gone_name
            if gone is None or len(lines) == len(agent.fallback_models):
                # the model held, or the list is used up and the original refusal stands
                return Result(result.code, lines + list(result.lines))
            nxt = agent.fallback_models[len(lines)]
            lines.append(fallback_line(agent.name, gone, nxt))
            using = replace(agent, model=nxt)

    if (agent.platform != "opencode" and not route_turn and not muse_turn) or not agent.models:
        return once(agent)[1]
    # The owner, 2026-12-12: "have it change across the free multiple models when one is used up". A model that answers
    # that its usage limit is reached is written down for the day, and the run is done again with the next model of the
    # agent's list. Each model is tried at most once in a run. Every gate of a run holds in every one of them.
    # Notes for the model that takes over (the owner, 2026-12-12). In a task's worktree the working model is asked to keep
    # its own notes; when a model is stopped, umwayi writes what the folder holds and hands it, with those notes, to the next.
    today, lines, note = str(clock())[:10], [], ""
    ask = modelturn.NOTES_ASK if workdir is not None and (agent.platform == "opencode" or agent.writes is True) else ""
    if ask:
        modelturn._exclude_notes(agent.workdir)
    for _ in range(1 + len(agent.models)):
        using = replace(turn_base, model=modelturn.model_now(root, turn_base, today))
        text = (note + "\n\nThe task:\n\n" if note else "") + prompt + ask
        if len(text.encode("utf-8")) > MAX_PROMPT_BYTES:
            text = prompt  # the task itself always fits: it was checked above
        if route_turn:  # G-0444: the model word of this turn; the CLI's own default sends no model flag
            forget_route()
            run, result = once(replace(using, model=None if using.model == ROUTE_DEFAULT_MODEL else using.model), text)
            used = route_usage_limit(result.code)
        else:
            run, result = once(using, text)
            used = getattr(run, "model_used_up", False)
        if not used:
            return Result(result.code, lines + list(result.lines))
        note = modelturn.handover_note(root, using, using.model, today)
        if modelturn.keep_handover(root, agent, note):
            lines.append(f"Agent {agent.name}: a handover note for the next model is in "
                         f"{kill.STATE_DIR}/{modelturn.HANDOVER_DIR}/{agent.name}.md.")
        kept = modelturn.mark_used_up(root, turn_base, using.model, today, text="\n".join(str(x) for x in result.lines[-20:]))
        after = modelturn.model_now(root, turn_base, today)
        if not kept or after == using.model or modelturn.all_used_up(root, turn_base, today):
            if kept and modelturn.mark_helper_limit(root, turn_base, today):  # G-0448: every model is used up, the helper is out for the day
                lines.append(modelturn.HELPER_LINE % (agent.name, limitwindows.back_text(modelturn.back_at(root, turn_base, today))))
            return Result(result.code, lines + list(result.lines)
                          + [f"Agent {agent.name}: no further model is left for today." if kept else
                             f"Agent {agent.name}: the used up model could not be written down, so no other one was tried."])
        lines.append(f"Agent {agent.name}: the model {using.model} is used up for today. The run is done again with {after}.")
    return Result(result.code, lines + list(result.lines))
