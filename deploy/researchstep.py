"""G-0657: the research collection step (owner 2026-12-25: agents answer from research, not from memory).

Before a main goal talk turn, a module or goal creation, a plan vote and a loop build, `ensure(root, topic, today)` looks in the
store (`umwayi/research.py`). When no stored item matches the topic words, or the newest matching one is older than
research.MAX_AGE_DAYS, it first runs the free search tool (`deploy/websearch.py`, G-0665, no model call); only when that returns nothing it asks one read only helper WITH web search to read the web for the topic. The helper returns JSON lines
`{"url": "https://...", "excerpt": "..."}`. The step stores each valid line. No paid search API: the helper CLI's own search.

If no helper with search answers, the step says so in one line, records `no research possible` for the topic and returns
possible False: an answer may then carry `Sources: none possible, because REASON` and the owner sees that line.

deploy/ may use the helper run path (`deploy.shadow._agent_run`, read only). `run` and `agents` are passed in by tests."""

from __future__ import annotations

import json
import os

from umwayi import research

SEARCH_AGENTS = research.SEARCH_PLATFORMS  # G-0658: PLATFORMS whose CLI searches the web; the names come from the roster (research.search_agents)
MAX_LINES = research.MAX_LINES
LINE_NONE = research.LINE_NONE
PROMPT = research.PROMPT
WHO = research.WHO
parse_lines = research.parse_lines


def _timed_run(root, name, prompt):
    """G-0670h (Q-1343): one helper web search turn. A judge turn is cut at shadow.JUDGE_TIMEOUT_S (90 s), too short for a web search:
    the limit is raised to research.RESEARCH_TIMEOUT_S for this call only. The slice deadline still caps it (ask_timeout takes the
    smaller of the two). The step runs before the judges start, so no judge turn sees the raised limit."""
    from deploy import shadow
    old = shadow.JUDGE_TIMEOUT_S
    shadow.JUDGE_TIMEOUT_S = max(old, research.RESEARCH_TIMEOUT_S)
    try:
        return shadow._agent_run(root, name, prompt)
    finally:
        shadow.JUDGE_TIMEOUT_S = old


def ensure(root, topic: str, today: str, run=None, agents=None, out=print, environ=None, search=None, capped=False) -> bool:
    """True when research exists for the topic (stored now or before), False when none is possible. With the check off
    (UMWAYI_RESEARCH=0) it does nothing and returns True. G-0687e (R3-11): with `capped` (a vote) a topic that needs a new collection counts among
    the day's new topics; past research.DAY_TOPIC_CAP of them it prints one fixed line and returns False, so the vote abstains. Never raises. `agents` are agent NAMES; None reads them from the roster."""
    env = os.environ if environ is None else environ
    if not research.enabled(env):
        return True
    try:
        if capped and research.needs_collect(root, topic, today):
            if research.topic_cap_hit(root, topic, today):
                out(research.LINE_TOPIC_CAP)
                return False
            research.note_topic(root, topic, today)
        if search is None:  # G-0665: the free tool first; without the `ddgs` library it returns nothing and the helpers answer
            from deploy import websearch
            search = websearch.search
        if agents is None:
            from umwayi import agents as roster
            agents = research.search_agents(roster.load(root))
        if run is None:
            run = _timed_run
        return research.collect(root, topic, today, run, agents, out=out, environ=env, search=search)
    except Exception:  # noqa: BLE001  the step never stops a talk
        out(LINE_NONE)
        return False
