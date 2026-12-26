"""G-0686e: one form for every log line of a slice: `YYYY-MM-DDTHH:MM:SSZ [tag] text`.

The log of a Modal run had four forms for the project: `project self: ...` (the container), `Project self: ...` (the panel steps), `[self] ...` (the
loops) and none (a line that was only a text). A CI log has one: the time, the job and the message. `tagged` brings a line to that form, `cut_words`
cuts a long text at a word and not in the middle of one (a build log shows `...` where it cuts), and `proxy_form` moves the date of a credential proxy
line to the front. Pure: no clock of its own unless `now` is not given; nothing here reads a file, opens a socket or starts a program."""
from __future__ import annotations

import re
import time

STAMP = r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ"
_STAMPED = re.compile(STAMP + r"(?: |\Z)")
_HAS_TAG = re.compile(r"\[[A-Za-z0-9_.-]{1,40}\](?: |\Z)")
_DOUBLE_TAG = re.compile(r"^(\[[A-Za-z0-9_.-]{1,40}\]) \1(?= |\Z)")
_PROXY = re.compile(r"Bedrock proxy: (\d{4}-\d\d-\d\d) (\d\d:\d\d:\d\d) ")
MARK = "..."


def cut_words(text, limit, mark=MARK) -> str:
    """`text` as it is when it fits `limit`, else cut at the last space before the limit with `mark` after it (at most `limit` characters in all).
    A text of one long word is cut at the limit. Never raises."""
    text = str(text)
    limit = max(len(mark) + 1, int(limit))
    if len(text) <= limit:
        return text
    room = limit - len(mark)
    head = text[:room]
    if text[room] != " " and " " in head:
        head = head.rsplit(" ", 1)[0]
    return head.rstrip(" ,.;:|/-") + mark


def stamp(now=None) -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(now))


def proxy_form(line) -> str:
    """`Bedrock proxy: 2026-12-25 23:43:33 49 call(s) ...` as `2026-12-25T23:43:33Z Bedrock proxy: 49 call(s) ...`; another line is unchanged."""
    text = str(line)
    got = _PROXY.match(text)
    if got is None:
        return text
    return f"{got[1]}T{got[2]}Z Bedrock proxy: " + text[got.end():]


def tagged(line, tag, now=None) -> str:
    """The time, then `[tag]`, then the text. A line that already has a time keeps it; one that already has a `[name]` keeps it. The older forms
    `project TAG: text` and `Project TAG: text` lose their prefix (the tag says it). A blank line stays blank."""
    text = proxy_form(line)
    if not text.strip():
        return text
    when = ""
    got = _STAMPED.match(text)
    if got:
        when, text = text[:20], text[got.end():]
    if not _HAS_TAG.match(text):
        if tag:
            for form in (f"project {tag}: ", f"Project {tag}: "):
                if text.startswith(form):
                    text = text[len(form):]
                    break
            text = f"[{tag}] {text}"
    text = _DOUBLE_TAG.sub(r"\1", text, count=1)  # G-0696a (S3-17): `[self] [self] text` (a line tagged by its maker and again by the printer) shows one tag
    return f"{when or stamp(now)} {text}"
