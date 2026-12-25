"""G-0682b: research for the module to goal stage (owner flow step 2, owner order 2026-12-25: research is mandatory).

`umwayi/goalgrow.py` asks its panel with the stored research of the current module in every prompt and refuses an answer with no
`Sources:` line. It cannot reach the web (umwayi/ imports no network library), so the pass is handed `collect(topic, today)`. This module
makes it: the same collection step as a plan or a main goal talk (`deploy/researchstep.py`: the free search tool first, then a read
only helper with web search), run once per module per day. Fixed line per collection comes from `research.collect`."""

from __future__ import annotations

from deploy import researchstep


def collector(root, run=None, agents=None, out=print, search=None):
    """A `collect(topic, today) -> bool` for goalgrow.grow. True when research exists for the topic, False when none is possible.
    `run`, `agents` and `search` are passed through to researchstep.ensure (tests give fakes). Never raises."""
    def collect(topic, today):
        return researchstep.ensure(root, topic, today, run=run, agents=agents, out=out, search=search)
    return collect
