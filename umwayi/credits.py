"""M4 f, the first part: the credit reading, a number and a date in `credits.yaml`, shown in `umwayi budget status`.

The Muse CLI shows no credit balance. With the owner's permission, Claude in Chrome reads the billing page ("Free credits in use") and the
figure goes into `credits.yaml` of the root, ROUNDED, with the date of the read, and nothing else: no card, no account, no page text.

    version: 1
    credits:
      muse:                 # a provider of units.yaml
        left_uu: 14000      # whole UU left when it was read, rounded down by the person who wrote it
        read: 2026-11-25    # the day of the read

A reading older than `STALE_DAYS` (a week) is due for a new read: the line says so and the owner is told once a week. It informs only: the
old figure is still used, and no run is stopped by its age (the owner, 2026-12-12; before this a reading older than two days stopped every
Muse run). A reading dated in the future is not used. Billing can lag by up to an hour, so a reading says what the page said,
not what is true now. The spend of the runs since the read is NOT counted per provider yet, and the line says so. This module reads the file
and writes nothing; no command starts, stops or refuses anything by it. The parser is strict: a problem has a line number and never the text.
"""
from __future__ import annotations

import os
import re
import stat
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from umwayi import miniyaml, units
from umwayi.errors import ConfigError

FILE_NAME = "credits.yaml"
MAX_BYTES = 16 * 1024
STALE_DAYS = 7  # a new reading is due once a week; a notice, never a stop
TOTAL_PROVIDER = "bedrock"  # G-0551: the one provider whose entry holds total_uu (see umwayi/bedrockgate.py)
_NAME = re.compile(r"^[a-z][a-z0-9-]{0,31}$")


@dataclass(frozen=True)
class Reading:
    left_uu: int  # for a provider with total_uu and no left_uu (bedrock): the total
    read: str  # YYYY-MM-DD
    total_uu: int | None = None  # G-0551: only bedrock names a total (the credits at the start, for the 5 percent stop)


class CreditsError(ConfigError):
    """credits.yaml is malformed. The message has a line number or a key name, never the text of the file."""


def parse(text: str) -> dict:
    """name -> Reading of a credits.yaml text. Raises CreditsError for anything it does not expect."""
    try:
        data = miniyaml.loads(text)
    except miniyaml.YamlError:
        raise CreditsError(f"{FILE_NAME}: the file is not valid YAML of the shape it expects") from None
    if not isinstance(data, dict) or set(data) != {"version", "credits"} or data["version"] != 1 or isinstance(data["version"], bool):
        raise CreditsError(f"{FILE_NAME}: the top level is exactly version: 1 and credits")
    raw = data["credits"]
    if not isinstance(raw, dict):
        raise CreditsError(f"{FILE_NAME}: credits must be a mapping of provider names")
    out = {}
    for name, item in raw.items():
        if not (isinstance(name, str) and _NAME.match(name)):
            raise CreditsError(f"{FILE_NAME}: a provider name is a lowercase letter, then lowercase letters, digits and '-'")
        if name == TOTAL_PROVIDER:  # G-0551: total_uu and read, and optionally left_uu (the credits left when read)
            if not isinstance(item, dict) or not {"total_uu", "read"} <= set(item) <= {"total_uu", "left_uu", "read"}:
                raise CreditsError(f"{FILE_NAME}: {name} has total_uu and read, and optionally left_uu, and nothing else")
            total = item["total_uu"]
            if isinstance(total, bool) or not isinstance(total, int) or not 1 <= total <= units.MAX_NUMBER:
                raise CreditsError(f"{FILE_NAME}: {name}.total_uu is a whole number of UU above zero")
            left = item.get("left_uu", total)
            if isinstance(left, bool) or not isinstance(left, int) or not 0 <= left <= total:
                raise CreditsError(f"{FILE_NAME}: {name}.left_uu is a whole number of UU, at most total_uu")
        else:
            if not isinstance(item, dict) or set(item) != {"left_uu", "read"}:
                raise CreditsError(f"{FILE_NAME}: {name} has exactly left_uu and read, and nothing else")
            total = None
            left = item["left_uu"]
            if isinstance(left, bool) or not isinstance(left, int) or not 0 <= left <= units.MAX_NUMBER:
                raise CreditsError(f"{FILE_NAME}: {name}.left_uu is a whole number of UU")
        when = item["read"]
        if not units._real_date(when):
            raise CreditsError(f"{FILE_NAME}: {name}.read is a real date YYYY-MM-DD")
        out[name] = Reading(left, when, total)
    return out


def read(root) -> dict:
    """The readings of `root`/credits.yaml, or {} when there is none. A link, a folder or a big file is a CreditsError."""
    path = Path(root) / FILE_NAME
    try:
        st = os.lstat(path)
    except FileNotFoundError:
        return {}
    except OSError:
        raise CreditsError(f"{FILE_NAME} cannot be read") from None
    if stat.S_ISLNK(st.st_mode) or not stat.S_ISREG(st.st_mode) or st.st_size > MAX_BYTES:
        raise CreditsError(f"{FILE_NAME} must be a regular file of at most {MAX_BYTES} bytes")
    try:
        return parse(path.read_bytes().decode("utf-8"))
    except (OSError, UnicodeDecodeError):
        raise CreditsError(f"{FILE_NAME} cannot be read as UTF-8") from None


def age_days(reading: Reading, today: str) -> int:
    return (date.fromisoformat(today) - date.fromisoformat(reading.read)).days


def is_stale(reading: Reading, today: str) -> bool:
    """True when a new reading is due: this one is STALE_DAYS old or more, or dated in the future."""
    age = age_days(reading, today)
    return age >= STALE_DAYS or age < 0


def usable(reading: Reading | None, today: str) -> bool:
    """True when the figure may be used for the stop line: there is a reading and it is not dated in the future (a clock or a
    typo: not trusted). Its age alone never makes it unusable."""
    return reading is not None and age_days(reading, today) >= 0


def lines(u, readings: dict, today: str) -> list:
    """The `umwayi budget status` lines of the readings. A provider that units.yaml does not name is said so, not hidden."""
    out = []
    for name, r in sorted(readings.items()):
        if r.total_uu is not None:
            continue  # the bedrock line needs the ledger: budget status writes it (umwayi/bedrockgate.py)
        age = age_days(r, today)
        if age < 0:
            state = "dated in the future, not used"
        elif is_stale(r, today):
            state = f"{age} day(s) old: a new reading is due (weekly); it is still used and nothing stops"
        else:
            state = f"{age} day(s) old"
        known = "" if name in u.providers else "; this provider is not in units.yaml"
        out.append(f"credits {name}: {r.left_uu} UU left when read on {r.read} ({state}); billing can lag by up to an hour, and the spend "
                   f"of runs since the read is not counted per provider yet{known}")
    return out
