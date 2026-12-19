"""The design tools of the UI workflow (G-0342): one public registry, rendered into the format each CLI helper reads.

The owner's rule (2026-12-19): the UI tools are used only as design tools, so that the builders build better UIs. They are
remote MCP servers that join a helper we already have; they are not helpers themselves, and they never judge or publish.
This module holds data and text only: the registry (names, endpoints, sign in kind), the argument list or text that adds a tool
to a helper's own MCP config, and the refusal of a publish action. It starts no program, opens no network connection and
writes no file: the caller does that later, after the owner says go. No key, token or secret is held here.
The facts come from the owner's reference file `free-design-mcp-cli-guide.md` and from each CLI's own help text
(read 2026-12-19), quoted in `FLAGS`. They are not checked against the vendor pages."""
from __future__ import annotations

import json
import re
from pathlib import Path

# name -> the public facts of one tool. `publishes` marks a tool whose hosting or preview link counts as publishing.
REGISTRY = {
    "stitch": {"url": "https://stitch.googleapis.com/mcp", "sign_in": "api_key", "makes": "screens and variants",
               "publishes": False, "enabled": True},
    "v0": {"url": "https://v0.app/api/mcp", "sign_in": "oauth", "makes": "one React component",
           "publishes": True, "enabled": True},
    "lovable": {"url": "https://mcp.lovable.dev", "sign_in": "oauth", "makes": "a prototype to look at",
                "publishes": True, "enabled": True},
    "canva": {"url": "https://mcp.canva.com/mcp", "sign_in": "oauth", "makes": "image assets",
              "publishes": False, "enabled": True},
    "gamma": {"url": "https://mcp.gamma.app/mcp", "sign_in": "oauth", "makes": "slides only",
              "publishes": False, "enabled": False},  # out of scope for UI
}

# platform -> "add" when the CLI's own help shows a command that adds a remote MCP server by URL, else None (never guessed).
FORMATS = {
    "claude-code": "add", "codex": "add", "copilot": "add", "opencode": "add", "muse": "add", "kiro": "add",
    "amp": "add", "droid": "add", "vibe": "add", "agy": "add",
    "kimi": None,  # `kimi mcp` answers `unknown command 'mcp'` (kimi 2.10.1): no way to add one, so no design tool
}

# platform -> the argument list that adds a remote server named {name} at {url}, and the line of that CLI's help it comes from.
_ADD = {
    "claude-code": (["claude", "mcp", "add", "--transport", "http", "{name}", "{url}"],
                    "claude mcp add --transport http sentry https://mcp.sentry.dev/mcp"),
    "codex": (["codex", "mcp", "add", "{name}", "--url", "{url}"], "codex mcp add [OPTIONS] <NAME> (--url <URL> | -- <COMMAND>...)"),
    "copilot": (["copilot", "mcp", "add", "--transport", "http", "{name}", "{url}"],
                "copilot mcp add --transport http <name> <url>"),
    "opencode": (["opencode", "mcp", "add", "{name}", "--url", "{url}"], "opencode mcp add [flags] <name>; --url string  URL for a remote MCP server"),
    "muse": (["muse", "mcp", "add", "{name}", "--url", "{url}"], "muse mcp add <name> --url <URL> [--user|--project]"),
    "kiro": (["kiro-cli", "mcp", "add", "--name", "{name}", "--url", "{url}"], "kiro-cli mcp add --name <NAME> --url <URL>"),
    "amp": (["amp", "mcp", "add", "{name}", "{url}"], "amp mcp add <name> <url>  (remote MCP server with auto-detected transport)"),
    "droid": (["droid", "mcp", "add", "--type", "http", "{name}", "{url}"], "droid mcp add [options] <name> <urlOrCommand...>; --type http"),
    "vibe": (["vibe", "mcp", "add", "{name}", "--url", "{url}", "--transport", "http"],
             "vibe mcp add <NAME_OR_URL> --url <URL> --transport <http|streamable-http|stdio>"),
    "agy": (["agy", "mcp", "add", "--type", "http", "{name}", "{url}"],
            "antigravity mcp add [flags] <name> <commandOrUrl>; --type 'stdio' or 'http'; flags before <name>"),
}
FLAGS = {platform: line for platform, (_argv, line) in _ADD.items()}

# platform -> the user level MCP config file, only where that CLI's own help names it. No format for the file is built:
# the `add` command above is the way in. Everything else is None (never guessed).
_CONFIG_FILE = {"copilot": (".copilot", "mcp-config.json"), "amp": (".config", "amp", "settings.json")}

# words of an action name that mean publishing, sharing or hosting
PUBLISH_WORDS = ("publish", "deploy", "host", "share", "domain")
# extra words for a tool whose registry `publishes` flag is true: its preview link or visibility settings are publishing too
PUBLISH_TOOL_WORDS = ("preview", "link", "invite", "visibility", "public")
LINE_PUBLISH = "Design: a publish action is refused (%s)."


def enabled() -> list:
    """The names of the tools that may be used, in registry order. Gamma is not among them."""
    return [name for name, t in REGISTRY.items() if t["enabled"]]


def _tool(name) -> dict:
    if name not in REGISTRY:
        raise ValueError("design tool: unknown tool")
    if not REGISTRY[name]["enabled"]:
        raise ValueError("design tool: this tool is not used")
    return REGISTRY[name]


def add_argv(platform: str, name: str) -> list:
    """The argument list that adds the tool `name` to the CLI helper of `platform`. ValueError for a platform that has no way
    to add one (`FORMATS` says None) and for an unknown or unused tool. Nothing is started."""
    tool = _tool(name)
    if FORMATS.get(platform) != "add":
        raise ValueError("design tool: this helper cannot use design tools")
    return [part.format(name=name, url=tool["url"]) for part in _ADD[platform][0]]


def render_claude(name: str) -> list:
    """The Claude Code command of the owner's file: `claude mcp add --transport http NAME URL`."""
    return add_argv("claude-code", name)


def render_codex(names) -> str:
    """The Codex CLI TOML of the owner's file: one `[mcp_servers.NAME]` block with the url, for each tool. The key of a tool
    that signs in with a key is never written here: it is the owner's."""
    blocks = []
    for name in names:
        blocks.append('[mcp_servers.%s]\nurl = "%s"\n' % (name, _tool(name)["url"]))
    return "\n".join(blocks)


def render_json(names) -> str:
    """The generic `mcpServers` JSON of the owner's file (Gemini CLI, Antigravity, Cursor, VS Code style)."""
    return json.dumps({"mcpServers": {name: {"url": _tool(name)["url"]} for name in names}}, indent=2)


def render_bridge(name: str) -> str:
    """The stdio bridge block of the owner's file, for a CLI that cannot speak remote HTTP: `mcp-remote` in front of the url."""
    return json.dumps({"mcpServers": {"%s-bridge" % name: {"command": "npx", "args": ["-y", "mcp-remote@latest", _tool(name)["url"]]}}},
                      indent=2)


def config_target(platform: str, home):
    """The path of the user level MCP config file of `platform` under `home`, only where that CLI's own help names it, else None."""
    parts = _CONFIG_FILE.get(platform)
    return None if parts is None else Path(home).joinpath(*parts)


def _words(action: str) -> set:
    """The lower case words of an action name: split on `_`, `-`, space and any other mark, and at a capital letter."""
    spaced = re.sub(r"(?<=[a-z0-9])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])", " ", action)
    return {w for w in re.split(r"[^A-Za-z0-9]+", spaced.lower()) if w}


def check_publish(action, tool=None):
    """None when the action may go. Otherwise the fixed refusal line. An action whose name holds a WORD of PUBLISH_WORDS is
    refused (by words, each taken as it begins: `published`, `hosting` and `domains` refuse, `republic`, `ghost` and `list_projects`
    pass, and so do `link` and `public` for a tool that does not publish). For a tool whose registry `publishes` flag is true, the words of PUBLISH_TOOL_WORDS are refused too. Anything that is
    not plain text is refused, and so is an unknown tool's `link` or `public`. Never a publish action: the owner's rule."""
    if not isinstance(action, str) or not action.strip():
        return LINE_PUBLISH % "unnamed"
    words = PUBLISH_WORDS
    if tool is not None and REGISTRY.get(tool, {}).get("publishes", True):  # an unknown tool counts as one that publishes
        words = PUBLISH_WORDS + PUBLISH_TOOL_WORDS
    if any(w.startswith(stem) for w in _words(action) for stem in words):  # a word that begins with a stem: publishing, hosted
        return LINE_PUBLISH % action.strip()[:60]
    return None
