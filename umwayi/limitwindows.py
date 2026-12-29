"""G-0456 (the owner, 2026-12-22: "you don't mark it out for the day, free usage limits are restored after a specific time period for each
agent; research and know when to have the helper back in rotation, or probe every hour"): when a helper or a model that hit its usage
limit is back.

A mark holds a return time (epoch seconds), not a day. Like a circuit breaker that goes half open, or an HTTP `Retry-After`:
1. The limit message may name the reset ("resets in 3 hours", "try again at 14:00", "retry after 90 seconds", a date). `parse_reset` reads
   it with small fixed patterns and gives the epoch, or None. The text is never kept.
2. Else the helper's own window from `WINDOWS` (a researched table, one source line each); a helper that is not in it waits one hour.
3. When the time passes, the helper is back in the rotation. Its next real ask is the probe. If that ask hits the limit again the mark
   is set again for `PROBE_S` (one hour) or the parsed time. No extra request is made to probe.

Pure functions, no network, no subprocess, no file. The files are read and written by `umwayi/roleseats.py` and `umwayi/modelturn.py`."""
from __future__ import annotations

import calendar
import datetime
import re
import time

DEFAULT_S = 3600  # a helper that is not in the table
PROBE_S = 3600  # after a probe that failed again
MIN_S, MAX_S = 60, 35 * 86400  # a parsed time outside this distance from now is not trusted
MAX_WAIT_S = 86400  # G-0470: a parsed wait is cut to this, so a wrong parse holds a helper out one day at most
RETAIN_S = 12 * 3600  # an expired mark is kept this long, so a limit hit right after the return reads as a failed probe
MONTH = "month_utc"  # the window is the rest of the calendar month, UTC

# helper (platform word) -> (seconds or MONTH, source). A source line is what was read on 2026-12-22; "unpublished" means the vendor states no
# free reset time, so the helper is probed after the default window. Each helper's own CLI help on the Mac names no reset time (names only were read).
WINDOWS = {
    "claude-code": (5 * 3600, "rolling 5 hour session window, weekly limit separate (support.claude.com limit reset; datacamp.com/tutorial/claude-code-usage-limits)"),
    "codex": (5 * 3600, "rolling 5 hour window and a weekly one (help.openai.com/en/articles/20001507; developers.openai.com/codex/pricing); `/status` shows the time"),
    "muse": (5 * 3600, "Muse Code limits run on a 5 hour and a weekly window, size unpublished (toolcolumn.com/learn/meta-muse-usage-limits-by-plan; third party)"),
    "kimi": (5 * 3600, "rolling 5 hour usage window (kimi.com/en/help/kimi-code/benefits, kimi.com/en/help/membership/membership-update-rules)"),
    "copilot": (MONTH, "premium request counters reset on the 1st of the month 00:00 UTC (docs.github.com copilot about-premium-requests)"),
    "cursor": (86400, "monthly on the billing date, a staff reply says weekly for Free; not fixed (cursor.com/help/models-and-usage/usage-limits); probed once a day"),
    "grok": (7200, "short rolling window about 2 hours and a weekly pool, free reset unpublished (docs.x.ai FAQ; fast.io/resources/grok-rate-limit-reset, third party)"),
    "amp": (3600, "free credit grant refreshes hourly, up to 10 USD a day (ampcode.com/news/amp-free-frontier, 2026-01; later pauses reported)"),
    "droid": (3600, "free pool answered 402 free_droid_core_unavailable; no free reset time published (docs.factory.ai/pricing); probed hourly"),
    "opencode": (3600, "free models answer 429 FreeUsageLimitError; no reset time published, the console shows it (opencode.ai/docs/zen); probed hourly"),
    "vibe": (3600, "free mode has the lowest limits, plan budget monthly, no free reset time published (help.mistral.ai/en/articles/698531); probed hourly"),
    "agy": (3600, "paid plans refresh every 5 hours (blog.google antigravity rate limits); free tier unpublished, so probed hourly"),
    "bedrock": (3600, "ThrottlingException is a 429 on the account quota per minute, no reset time is given; the default hour, then one probe (docs.aws.amazon.com/bedrock/latest/userguide/troubleshooting-api-error-codes.html, read 2026-12-23)"),
    "bedrock-aider": (3600, "ThrottlingException is a 429 on the account quota per minute, no reset time is given; the default hour, then one probe (docs.aws.amazon.com/bedrock/latest/userguide/troubleshooting-api-error-codes.html, read 2026-12-23)"),
    "hermes": (3600, "depends on the provider behind it; `hermes usage` shows account windows (its own help); probed hourly"),
}


def window_s(platform, now=None) -> int:
    """Seconds from `now` until a helper that hit its limit is tried again."""
    entry = WINDOWS.get(platform)
    if entry is None:
        return DEFAULT_S
    value = entry[0]
    if value == MONTH:
        t = time.gmtime(time.time() if now is None else now)
        nxt = calendar.timegm((t.tm_year + (t.tm_mon == 12), t.tm_mon % 12 + 1, 1, 0, 0, 0))
        return max(MIN_S, int(nxt - (time.time() if now is None else now)))
    return int(value)


def is_month_guess(epoch) -> bool:
    """N44 (R1): True when `epoch` is the last second of a UTC month, the value the MONTH guess of `window_s` gives (next month start minus one
    second). A pure test of the signature; a stated time that ends a month alike costs one extra probe, no more."""
    try:
        if isinstance(epoch, bool) or not isinstance(epoch, (int, float)) or epoch <= 0:
            return False
        t = time.gmtime(int(epoch) + 1)
        return t.tm_mday == 1 and t.tm_hour == 0 and t.tm_min == 0 and t.tm_sec == 0
    except (ValueError, OverflowError, OSError):
        return False


_UNITS = {"s": 1, "sec": 1, "secs": 1, "second": 1, "seconds": 1, "m": 60, "min": 60, "mins": 60, "minute": 60, "minutes": 60,
          "h": 3600, "hr": 3600, "hrs": 3600, "hour": 3600, "hours": 3600, "d": 86400, "day": 86400, "days": 86400}
_ALT = r"seconds?|secs?|minutes?|mins?|hours?|hrs?|days?|[smhd]"
_UNIT = r"(?:" + _ALT + r")(?![A-Za-z])"  # G-0470: not `\b`, so `69h19m14s` (the real Antigravity text) reads
_AMOUNT = re.compile(r"(\d+(?:\.\d+)?)\s*(" + _ALT + r")(?![A-Za-z])", re.I)
_IN = re.compile(r"(?:reset|resets|retry|try again|available|back|refresh(?:es)?)[^.\n]{0,40}?\b(?:in|after)\s+((?:\d+(?:\.\d+)?\s*" + _UNIT + r"[\s,and]*){1,3})", re.I)
_RETRY_HEADER = re.compile(r"retry-after\s*[:=]\s*(\d{1,7})\b", re.I)
_ZONE = r"(?:\(([A-Za-z][A-Za-z_]*(?:/[A-Za-z_+\-0-9]+)*)\)|\b(utc|gmt)\b|\b(z)\b)?"
# G-0482: a wall clock time, with `at` or bare: `resets at 14:00 UTC`, `resets 3pm`, `resets 4:30pm (Asia/Calcutta)`, `resets 15:00`. A bare number
# with no colon and no am/pm is not a time.
_AT_TIME = re.compile(r"(?:reset|resets|retry|try again|available|back|refresh(?:es)?)(?:[^.\n]{0,40}?\bat)?\s+(\d{1,2})(?::(\d{2}))?\s*(am|pm)?(?![\w:])\s*" + _ZONE, re.I)
_ISO = re.compile(r"(?:reset|resets|retry|try again|available|back|refresh(?:es)?)[^.\n]{0,40}?\b(\d{4})-(\d{2})-(\d{2})(?:[T ](\d{2}):(\d{2})(?::(\d{2}))?)?\s*(?:z|utc)?", re.I)
_EPOCH = re.compile(r"reset[s_ ]*(?:at|time)?\W{0,3}(1[5-9]\d{8})\b", re.I)


def _clock(text, now):
    """The next wall time after `now` that a `resets 3pm` style text names. A zone in brackets is read with `zoneinfo`; no zone reads as UTC
    (UNVERIFIED: the Claude Code line prints the time in the machine's own zone, which is not known here). A zone that is not known gives None."""
    m = _AT_TIME.search(text)
    if not m or (m.group(2) is None and not m.group(3)):
        return None
    hh, mm, half = int(m.group(1)), int(m.group(2) or 0), (m.group(3) or "").lower()
    if half and not 1 <= hh <= 12:
        return None
    if half == "pm" and hh < 12:
        hh += 12
    elif half == "am" and hh == 12:
        hh = 0
    if hh >= 24 or mm >= 60:
        return None
    zone = m.group(4)
    if zone:
        tz = _zone(zone)
        if tz is None:  # unknown zone, or no zone data on this machine
            return None
        local = datetime.datetime.fromtimestamp(now, tz)
        cand = local.replace(hour=hh, minute=mm, second=0, microsecond=0)
        found = int(cand.timestamp())
        if found <= now + MIN_S:
            found = int((cand + datetime.timedelta(days=1)).replace(hour=hh, minute=mm).timestamp())
        return found
    t = time.gmtime(now)
    found = calendar.timegm((t.tm_year, t.tm_mon, t.tm_mday, hh, mm, 0))
    return found + 86400 if found <= now + MIN_S else found


# The Claude Code CLI prints some zones by their old names (`Asia/Calcutta` in a real report). A machine whose tz data has no
# legacy links (a newer Ubuntu image keeps them in a separate package) knows only the new name, so the new name is tried second.
LEGACY_ZONES = {"Asia/Calcutta": "Asia/Kolkata", "Asia/Saigon": "Asia/Ho_Chi_Minh", "Asia/Katmandu": "Asia/Kathmandu",
                "Asia/Rangoon": "Asia/Yangon", "Asia/Dacca": "Asia/Dhaka", "Europe/Kiev": "Europe/Kyiv",
                "America/Buenos_Aires": "America/Argentina/Buenos_Aires"}


def _zone(name):
    """The `zoneinfo` zone of a name, the old name's new spelling second; None when neither is known here."""
    try:
        from zoneinfo import ZoneInfo
    except ImportError:
        return None
    for word in (name, LEGACY_ZONES.get(name)):
        if not word:
            continue
        try:
            return ZoneInfo(word)
        except Exception:
            continue
    return None


def parse_reset(text, now) -> int | None:
    """The epoch (seconds) a limit message says the limit is lifted, or None. Reads fixed patterns only: "resets in 3 hours", "try again in
    2h 15m", "retry after 90 seconds", `Retry-After: 120`, "resets at 14:00 UTC" (the next such time), an ISO date or date time, and a
    10 digit epoch after the word reset. A time less than a minute or more than 35 days away is not trusted; a time more than 24 hours
    away is cut to 24 hours (`MAX_WAIT_S`, G-0470), as a client caps an HTTP `Retry-After` it does not trust."""
    if not isinstance(text, str) or not text or not isinstance(now, (int, float)):
        return None
    found = None
    m = _RETRY_HEADER.search(text)
    if m:
        found = now + int(m.group(1))
    if found is None:
        m = _IN.search(text)
        if m:
            total = sum(float(n) * _UNITS[u.lower()] for n, u in _AMOUNT.findall(m.group(1)))
            found = now + total if total > 0 else None
    if found is None:
        m = _EPOCH.search(text)
        if m:
            found = int(m.group(1))
    if found is None:
        m = _ISO.search(text)
        if m:
            y, mo, d, hh, mm, ss = (int(x) if x else 0 for x in m.groups())
            try:
                found = calendar.timegm((y, mo, d, hh, mm, ss))
            except (OverflowError, ValueError):
                found = None
    if found is None:
        found = _clock(text, now)
    if found is None or not MIN_S <= found - now <= MAX_S:
        return None
    return int(min(found, now + MAX_WAIT_S))


def cut_hours(text, now) -> int:
    """G-0686d (R1-22): the hours a limit text names when that wait is longer than `MAX_WAIT_S` (so `parse_reset` cut it), else 0. For one fixed
    line that says the cut was made; the reset text is never kept."""
    try:
        m = _IN.search(text) if isinstance(text, str) else None
        if not m:
            return 0
        total = sum(float(n) * _UNITS[u.lower()] for n, u in _AMOUNT.findall(m.group(1)))
        return int(total // 3600) if MIN_S <= total <= MAX_S and total > MAX_WAIT_S else 0
    except (ValueError, KeyError, TypeError):
        return 0


def until_for(platform, text, now, again=False) -> int:
    """The return time of a helper or a model that hit its limit now: the time the message names, else one hour after a failed probe
    (`again`), else the helper's window."""
    parsed = parse_reset(text, now)
    if parsed is not None:
        return parsed
    return int(now) + (PROBE_S if again else window_s(platform, now))


def end_of_day(day) -> int:
    """The epoch of the end of a UTC day word (YYYY-MM-DD): how an old day record reads. A bad word reads as long past (0)."""
    try:
        y, m, d = (int(x) for x in str(day).split("-"))
        return calendar.timegm((y, m, d, 23, 59, 59)) + 1
    except (ValueError, OverflowError):
        return 0


def start_of_day(day) -> int:
    """The epoch of the start of a UTC day word, or 0."""
    end = end_of_day(day)
    return end - 86400 if end else 0


def back_text(epoch) -> str:
    """`YYYY-MM-DD HH:MM UTC` for a return time, for the fixed lines."""
    try:
        return time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime(int(epoch)))
    except (OverflowError, ValueError, OSError, TypeError):
        return "a later time"
