"""Layer 1: config file (umwayi.json).

Fail closed: a missing or invalid config is an error, never an empty
private list.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

from umwayi.fsutil import NotRegular, TooBig, read_regular

from umwayi.errors import ConfigError

CONFIG_NAME = "umwayi.json"
MAX_CONFIG_BYTES = 64 * 1024  # an umwayi.json larger than this is refused unread (S.2)
_REQUIRED = {"memory_dir", "private_paths"}
_OPTIONAL = {"social_channels", "provenance", "goal_pr", "open_pull_requests",  # layer 7: channel names for the social helper; W49: {"record": true}
             "project_name", "pr_header", "own_files", "test_command", "tools",
             "commit_author"}  # muse try 7, decouple: the project's own file (umwayi/anyproject.py reads and
# validates them, falling back to today's values; the config keeps only the private list from this file)
_CHANNEL = re.compile(r"^[a-z][a-z0-9-]{0,19}$")
MAX_CHANNELS = 5


@dataclass(frozen=True)
class Config:
    root: Path
    memory_dir: str
    private_paths: tuple[str, ...]
    social_channels: tuple[str, ...] = ()
    provenance_record: bool = False  # W49: write a provenance record for each task that reaches `in review` (off by default)
    provenance_key: str | None = None  # W49: the file of the owner's public key that signs the records (never a private key)
    open_pull_requests: int = 1  # Q-0355: how many pull requests of umwayi may be open at once, one for a goal (1 to 4)
    goal_pr: str = "task"  # G-0256: `goal` publishes a whole goal as one pull request (umwayi/goalbranch.py); `task` is one each


def _clean_rel(value: object, what: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ConfigError(f"config: {what} must be a non-empty string")
    v = value.strip().replace("\\", "/")
    while v.startswith("./"):
        v = v[2:]
    v = v.rstrip("/")
    if not v:
        raise ConfigError(f"config: {what} must name a path inside the root")
    if v.startswith("/") or (len(v) > 1 and v[1] == ":"):
        raise ConfigError(f"config: {what} must be relative to the root")
    if ".." in PurePosixPath(v).parts:
        raise ConfigError(f"config: {what} must not contain '..'")
    return v


def load_config(root: Path) -> Config:
    root = Path(root)
    path = root / CONFIG_NAME
    try:
        raw = read_regular(path, MAX_CONFIG_BYTES).decode("utf-8")
    except TooBig:
        raise ConfigError(f"config: {CONFIG_NAME} is larger than {MAX_CONFIG_BYTES} bytes") from None
    except NotRegular:
        raise ConfigError(f"config: {CONFIG_NAME} must be a regular file") from None
    except OSError:
        raise ConfigError(f"config: cannot read {CONFIG_NAME} in the root") from None
    except UnicodeDecodeError:
        raise ConfigError(f"config: {CONFIG_NAME} is not valid UTF-8") from None
    try:
        data = json.loads(raw)
    except ValueError:
        raise ConfigError(f"config: {CONFIG_NAME} is not valid JSON") from None
    if not isinstance(data, dict):
        raise ConfigError("config: top level must be an object")
    unknown = set(data) - _REQUIRED - _OPTIONAL
    if unknown:
        raise ConfigError("config: unknown key(s) found")
    missing = _REQUIRED - set(data)
    if missing:
        raise ConfigError("config: missing required key(s): " + ", ".join(sorted(missing)))
    memory_dir = _clean_rel(data["memory_dir"], "memory_dir")
    priv = data["private_paths"]
    if not isinstance(priv, list):
        raise ConfigError("config: private_paths must be a list")
    private = tuple(_clean_rel(p, "private_paths entry") for p in priv)
    channels = _channels(data.get("social_channels", []))
    prov = data.get("provenance", {})
    key = prov.get("public_key") if isinstance(prov, dict) else None
    if (not isinstance(prov, dict) or set(prov) - {"record", "public_key"} or not isinstance(prov.get("record", False), bool)
            or (key is not None and (not isinstance(key, str) or not key.startswith("/") or "\x00" in key))):
        raise ConfigError('config: provenance must be an object with "record": true or false and an optional "public_key": an absolute path')
    goal_pr = data.get("goal_pr", "task")
    if goal_pr not in ("task", "goal"):
        raise ConfigError('config: goal_pr must be "task" or "goal"')
    slots = data.get("open_pull_requests", 1)
    if isinstance(slots, bool) or not isinstance(slots, int) or not 1 <= slots <= 4:
        raise ConfigError("config: open_pull_requests must be a number from 1 to 4")
    return Config(root=root, memory_dir=memory_dir, private_paths=private, social_channels=channels,
                  provenance_record=prov.get("record", False), provenance_key=key, goal_pr=goal_pr,
                  open_pull_requests=slots)


def _channels(value: object) -> tuple[str, ...]:
    if not isinstance(value, list):
        raise ConfigError("config: social_channels must be a list")
    if len(value) > MAX_CHANNELS:
        raise ConfigError(f"config: social_channels has more than {MAX_CHANNELS} names")
    for c in value:
        if not isinstance(c, str) or not _CHANNEL.match(c):
            raise ConfigError("config: each social_channels name must be lowercase letters, digits and '-' (up to 20)")
    if len(set(value)) != len(value):
        raise ConfigError("config: social_channels has a name twice")
    return tuple(value)
