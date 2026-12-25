"""G-0665 (owner yes 2026-12-25): free web search for the research step and for every agent with a shell. No API key.

`search(query)` asks the `ddgs` library (a metasearch library, pinned in the Modal image as `modal_projects.SEARCH_PIP`) and returns
`[{"url": "https://...", "excerpt": "..."}]`. Only https results, control characters stripped, lengths capped, duplicates dropped.
It never raises: on a failure it returns [] and `last_cause` names the cause in one word. Everything it returns is untrusted data
(docs/untrusted-content.md): the research store refuses a secret and a bad source before it keeps an item.

CLI: `python3 -m deploy.websearch WORDS` prints one JSON line per result (the shape of a research helper reply) and exits 0 always,
so a failed search never fails an agent's run. deploy/ may use the network through the library; umwayi/ may not.
`ddgs` is imported inside the function: the module imports without it, and tests pass a fake class as `ddgs`."""

from __future__ import annotations

import json
import re
import sys

MAX_URL = 300
MAX_EXCERPT = 400
MAX_RESULTS = 6
_CONTROL = re.compile(r"[\x00-\x1f\x7f-\x9f]")

last_cause = ""  # "" after a good search, else one word: no_query, no_library, failed, none


def _clean(value, limit: int) -> str:
    return " ".join(_CONTROL.sub(" ", value).split())[:limit] if isinstance(value, str) else ""


BACKENDS = ("auto", "auto", "bing")  # the third try names one engine that answered in a real run


def search(query: str, max_results: int = MAX_RESULTS, ddgs=None) -> list:
    """Results as [{"url", "excerpt"}]; [] when nothing was found or the search failed (see `last_cause`). Never raises."""
    global last_cause
    last_cause = ""
    try:
        text = _clean(query, 200)
        if not text:
            last_cause = "no_query"
            return []
        cap = max(1, min(int(max_results), 20))
        if ddgs is None:
            try:
                from ddgs import DDGS as ddgs  # noqa: N811  the library is only in the Modal image
            except ImportError:
                last_cause = "no_library"
                return []
        rows, raised = None, False
        for backend in BACKENDS:  # G-0665: a real run of ddgs 9.16.1 answered 2 of 5 calls with "auto" (the others raised "No results found"), so it is tried again
            try:
                rows = ddgs().text(text, max_results=cap, backend=backend)
            except Exception:  # noqa: BLE001  one failed try is not the end
                rows, raised = None, True
            if rows:
                break
        out, seen = [], set()
        for row in rows or []:
            if not isinstance(row, dict):
                continue
            url = _clean(row.get("href"), MAX_URL)
            excerpt = _clean(row.get("body"), MAX_EXCERPT) or _clean(row.get("title"), MAX_EXCERPT)
            if not url.startswith("https://") or not excerpt or url in seen:
                continue
            seen.add(url)
            out.append({"url": url, "excerpt": excerpt})
            if len(out) >= cap:
                break
        if not out:
            last_cause = "failed" if raised and not rows else "none"
        return out
    except Exception:  # noqa: BLE001  a failed search never stops a run
        last_cause = "failed"
        return []


def main(argv=None, out=print, ddgs=None) -> int:
    args = sys.argv[1:] if argv is None else list(argv)
    for item in search(" ".join(args), ddgs=ddgs):
        out(json.dumps(item, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
