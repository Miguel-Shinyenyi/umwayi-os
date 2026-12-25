"""G-0529 (G-0508 open part): the one table of reason words for a gh call that did not give an answer, and the one function that
reads the word kept. `umwayi/goalpr.py` (the call) and `umwayi/goalci.py` (the CI runs reader) both use it, so a word is added
once. Pure: no network, no subprocess, no file. A word is a fixed short name, never any text of GitHub."""

import re

GH_ERROR = "gh_error"  # the word for a failed call whose stderr matches no mark, and for a failure with no word kept
FLAG = "flag"  # G-0593: an old gh that does not know a flag or subcommand of the call
FIELD = "field"  # gh does not know a --json field
UNKNOWN = "unknown"  # the word for a reader that was asked before any word was kept

# the words of a failed call, in the order the marks are tried: (word, marks found in the lower cased stderr)
CALL_TABLE = (("permission", ("resource not accessible", "http 403", "must have admin", "saml")),
              ("auth", ("http 401", "gh auth login", "bad credentials", "not logged in", "authentication")),
              ("rate_limit", ("rate limit",)), ("not_found", ("http 404", "could not resolve", "not found")),
              ("field", ("unknown json field",)),
              ("flag", ("unknown flag", "unknown shorthand flag", "unknown command")), ("network", ("error connecting", "timeout", "dial tcp", "tls")))
CALL_WORDS = ("timeout", "no_gh") + tuple(w for w, _m in CALL_TABLE) + (GH_ERROR,)  # `timeout` and `no_gh` are set where the call starts
# the words of an answer that came but could not be used, and of a call never made
BAD_CALL, NOT_JSON, NOT_LIST, BAD_ROW = "bad_call", "not_json", "not_list", "bad_row"
READ_WORDS = (BAD_CALL, NOT_JSON, NOT_LIST, BAD_ROW)
ALL_WORDS = CALL_WORDS + READ_WORDS + (UNKNOWN,)


def why_word(stderr) -> str:
    """One fixed word for the stderr of a failed gh call, so a log line says why without any text of GitHub in it."""
    t = (stderr or b"").decode("utf-8", "replace").lower()
    for word, marks in CALL_TABLE:
        if any(m in t for m in marks):
            return word
    return GH_ERROR


LINE_MAX = 160
_SECRETS = re.compile(r"(?:gh[pousr]_[A-Za-z0-9_]{8,}|github_pat_[A-Za-z0-9_]{8,}|(?i:bearer|token|basic)\s+[A-Za-z0-9._~+/=-]{8,}"
                      r"|[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}|[A-Za-z0-9_-]{32,})")


def last_line(stderr) -> str:
    """G-0593: the last non-empty line of a failed gh call's stderr for one log line: tokens, emails and any long opaque string
    are replaced by `<hidden>`, control characters by a space, and the line is cut at LINE_MAX. "" when there is none. Seen live
    (e2e23): the word `gh_error` alone could not tell an old gh from a token without the right permission."""
    text = (stderr or b"").decode("utf-8", "replace")
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    if not lines:
        return ""
    line = _SECRETS.sub("<hidden>", "".join(c if c.isprintable() else " " for c in lines[-1]))
    return line if len(line) <= LINE_MAX else line[:LINE_MAX - 3] + "..."


def kept_word(kept, default=UNKNOWN) -> str:
    """The word kept by a call or a reader, or `default` when none was kept."""
    return kept if isinstance(kept, str) and kept else default
