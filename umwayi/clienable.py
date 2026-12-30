"""G-0427 (owner, 2026-12-21): the owner switches each CLI on or off and uses whichever they want. One reading function for every
place that decides whether a CLI may be probed, counted, warmed or started. Pure rules and fixed lines; it starts no program and
reads no network.

A CLI is ON unless it is off by default (kimi and amp: the free rule refuses both) or the owner turned it off. Three ways, in this order:
the word `0` or `1` in the environment variable `UMWAYI_CLI_<NAME>` (local runs, and the words a slice passes on to its driver); else
the owner's flag file `SWITCH_CLI_<NAME>` next to the snapshots, holding the word `on` or `off` (the owner writes it with
`python3 -m deploy.container cli PROJECT enable|disable NAME`; `reset NAME` removes it); else the default. A CLI the free rule refuses
(`routeplatform.FREE_RULE`) stays refused when switched on: the switch never bypasses that rule."""
from __future__ import annotations

import os
from pathlib import Path

from umwayi import routeplatform

CLIS = ("claude", "muse", "opencode", "codex", "copilot", "kimi", "amp", "droid", "vibe", "agy", "cursor", "grok", "gemini", "hermes", "bedrock", "bedrock-opencode", "bedrock-aider", "bedrock-judges")
DEFAULT_OFF = ("kimi", "amp", "bedrock", "bedrock-judges")  # kimi and amp: the free rule refuses both (routeplatform.FREE_RULE); the owner may still switch them on, the rule still refuses. G-0548: bedrock is a paid route, off until the owner enables it (docs/bedrock.md). G-0559 (owner order 2026-12-24): the two harness routes bedrock-opencode and bedrock-aider are ON by default, one switch each, and a word 0 turns each off (docs/bedrock-harnesses.md); the text route bedrock stays off. n56 (owner 2026-12-30): bedrock-judges is a switch, not a CLI: OFF by default, it lets the read only Bedrock OpenCode rows sit as judges (docs/bedrock-harnesses.md); the code never turns it on
PLATFORM_CLI = {"claude-code": "claude", "antigravity": "agy"}  # the platform word of agents.yaml -> the CLI name
ENV_PREFIX = "UMWAYI_CLI_"
FLAG_PREFIX = "SWITCH_CLI_"
SOURCES = ("env", "owner", "default")

LINE_OFF = "Agent %s: the CLI %s is switched off (enable with: python3 -m deploy.container cli PROJECT enable %s). Nothing was started. (exit 2)"
LINE_LIST = "CLI %s: %s (%s)"
LINE_UNKNOWN = "project %s: no CLI named %s; the names are %s."
LINE_SET = "project %s: CLI %s is now %s; it is read at the next slice."
LINE_RESET = "project %s: CLI %s is back to its default (%s); it is read at the next slice."
LINE_NOT_WRITTEN = "project %s: the CLI flag could not be written next to the snapshots."
GROUPS = {"bedrock-harnesses": ("bedrock-opencode", "bedrock-aider")}  # G-0565: one word for both Bedrock harness switches: `disable bedrock-harnesses` turns both off, `enable` and `reset` likewise
USAGE = "usage: python3 -m deploy.container cli PROJECT list | enable NAME... | disable NAME... | reset NAME... [--projects FILE] [--store DIR]  (NAME is a CLI name or the group word bedrock-harnesses)"


def env_name(cli) -> str:
    return ENV_PREFIX + str(cli).upper().replace("-", "_")  # G-0554: a dash is no shell name (bedrock-opencode is UMWAYI_CLI_BEDROCK_OPENCODE)


def flag_name(cli) -> str:
    return FLAG_PREFIX + str(cli).upper().replace("-", "_")


ROUTE_CLI = {("opencode", "amazon-bedrock"): "bedrock-opencode"}  # G-0554: (platform, provider) of an agent row -> the CLI switch of that route


def cli_of(platform, provider=None) -> str:
    """The CLI name of an agent platform word (`claude-code` is `claude`, `antigravity` is `agy`); the word itself otherwise. With a `provider`, an OpenCode
    agent on the Bedrock route is `bedrock-opencode` (G-0554): its own switch, on by default since G-0559."""
    if not isinstance(platform, str):
        return ""
    return ROUTE_CLI.get((platform, provider)) or PLATFORM_CLI.get(platform, platform)


def default_on(cli) -> bool:
    return cli not in DEFAULT_OFF


def flag_word(store, cli):
    """The word of the owner's flag file (`on` or `off`), else None (no file, an unreadable file or any other word)."""
    if store is None or cli not in CLIS:
        return None
    try:
        word = (Path(store) / flag_name(cli)).read_text(encoding="ascii", errors="replace").strip()[:8]
    except OSError:
        return None
    return word if word in ("on", "off") else None


def state(cli, environ=None, store=None) -> tuple:
    """(on, source) of one CLI: source is `env`, `owner` or `default`. An unknown name is off by default."""
    if cli not in CLIS:
        return False, "default"
    env = str((os.environ if environ is None else environ).get(env_name(cli), "")).strip()
    if env in ("0", "1"):
        return env == "1", "env"
    word = flag_word(store, cli)
    if word is not None:
        return word == "on", "owner"
    return default_on(cli), "default"


def is_on(cli, environ=None, store=None) -> bool:
    return state(cli, environ, store)[0]


def agent_is_on(platform, environ=None, provider=None) -> bool:
    """True when the CLI of an agent platform is switched on (a platform that is no known CLI is not governed here). `provider` (G-0554) is the
    provider word of an OpenCode row: `amazon-bedrock` asks the `bedrock-opencode` switch."""
    cli = cli_of(platform, provider)
    return True if cli not in CLIS else is_on(cli, environ)


def off_line(agent_name, platform, provider=None) -> str:
    cli = cli_of(platform, provider)
    return LINE_OFF % (agent_name, cli, cli)


def export(store, environ) -> None:
    """Put the owner's flags into `environ` as the words of ENV_PREFIX, unless that word is already there: every later reader
    (the probes of the container, the driver child) then needs the environment only."""
    if environ is None:
        return
    for cli in CLIS:
        if str(environ.get(env_name(cli), "")).strip() in ("0", "1"):
            continue
        word = flag_word(store, cli)
        if word is not None:
            environ[env_name(cli)] = "1" if word == "on" else "0"


def passed_on(environ) -> dict:
    """The words of ENV_PREFIX in `environ` that a child gets (only `0` and `1`)."""
    out = {}
    for cli in CLIS:
        word = str((environ or {}).get(env_name(cli), "")).strip()
        if word in ("0", "1"):
            out[env_name(cli)] = word
    return out


def set_flag(store, cli, on) -> bool:
    """Write the owner's flag (`on`: True or False), or remove it (`on` None). False when the name is unknown or the folder cannot be written."""
    if cli not in CLIS:
        return False
    path = Path(store) / flag_name(cli)
    try:
        if on is None:
            if path.exists():
                path.unlink()
        else:
            Path(store).mkdir(parents=True, exist_ok=True)
            path.write_text(("on" if on else "off") + "\n", encoding="ascii")
        return True
    except OSError:
        return False


def list_lines(environ=None, store=None) -> list:
    """One fixed line per CLI: `CLI name: on|off (default|set by the owner|set by the environment[, off by the free rule])`."""
    lines = []
    for cli in CLIS:
        on, source = state(cli, environ, store)
        why = {"default": "default", "owner": "set by the owner", "env": "set by the environment"}[source]
        if on and cli in routeplatform.FREE_RULE:
            lines.append(LINE_LIST % (cli, "off", "off by the free rule: " + routeplatform.FREE_RULE[cli]))
        else:
            lines.append(LINE_LIST % (cli, "on" if on else "off", why))
    return lines


def command(argv, store, project_id, environ=None, out=print) -> int:
    """The owner's command words after `cli PROJECT`: `list`, `enable NAME...`, `disable NAME...`, `reset NAME...`. One or more names; the group word
    `bedrock-harnesses` stands for `bedrock-opencode` and `bedrock-aider` (G-0565). Every name is checked before any flag is written. Exit 0, 64 (a bad
    word) or 2 (a flag could not be written)."""
    if argv == ["list"]:
        for line in list_lines(environ, store):
            out(line)
        return 0
    if len(argv) < 2 or argv[0] not in ("enable", "disable", "reset"):
        out(USAGE)
        return 64
    verb, clis = argv[0], []
    for word in argv[1:]:
        for cli in GROUPS.get(word, (word,)):
            if cli not in CLIS:
                out(LINE_UNKNOWN % (project_id, cli, ", ".join(CLIS + tuple(GROUPS))))
                return 64
            if cli not in clis:
                clis.append(cli)
    for cli in clis:
        if not set_flag(store, cli, None if verb == "reset" else verb == "enable"):
            out(LINE_NOT_WRITTEN % project_id)
            return 2
        if verb == "reset":
            out(LINE_RESET % (project_id, cli, "on" if default_on(cli) else "off"))
        else:
            out(LINE_SET % (project_id, cli, "on" if verb == "enable" else "off"))
    return 0
