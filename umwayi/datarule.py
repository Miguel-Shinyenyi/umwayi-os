"""The data rule: which helper may be sent a user's chat or project text (G-0306 point 3, G-0332).

One copy, here, because the goal loop (`umwayi/goalrun.py`, through `umwayi/seats.py`) and the deploy side
(`deploy/accountwire.py`) both need it and `umwayi/` never imports `deploy`. Pure: it reads agents.yaml and units.yaml of the
root and nothing else."""
from __future__ import annotations

import time
from pathlib import Path


# The agent platforms whose data rule the owner decided before units.yaml listed providers. Every other platform or route
# needs a `providers` entry in units.yaml, or no helper on it sees a user's text (fail closed; G-0307 point 2).
DATA_RULE_DECIDED = ("claude-code", "kiro", "opencode")


def reads_user_text(root, name, today=None) -> bool:
    """True when the helper `name` (an agent of agents.yaml) may be sent a user's chat or project text. The facts come from main's own data.
    OWNER REVERSAL 2026-12-26: the projects are open source, so a root with `public: true` in units.yaml sends the text to every known agent,
    the signed out free OpenCode route and Muse's free credits route too ("the provider may train on it" no longer withholds anything there).
    A NON public root keeps the hard rule: a helper over a route on which the provider may train on or use what it is sent never receives it.
      - an opencode agent on a route in `agents.FREE_OPENCODE_ROUTES` (the signed out free tier) is out;
      - an agent whose platform is a provider in units.yaml with `cost_kind: free_credits` is out (Muse today);
      - a platform with no `providers` entry in units.yaml is out unless it is in DATA_RULE_DECIDED (G-0307 point 2);
      - a helper the agents file does not list, or a file that does not load, is out in every root (it fails closed)."""
    try:
        from umwayi import agents, bedrockgate, units
        found = agents.find(agents.load(root), name)
        loaded = units.load(Path(root), today or time.strftime("%Y-%m-%d", time.gmtime()))
        if loaded.public:  # owner 2026-12-26: an open source root, every known agent may be sent the text
            return True
        if found.platform == "opencode" and agents.opencode_route_is_free(found.provider):
            return False
        provider = loaded.providers.get("bedrock" if found.platform in bedrockgate.PLATFORMS else found.platform)  # G-0576: the Aider route spends the Bedrock credits, so it has the Bedrock row's data rule
        if provider is not None:
            return provider.cost_kind != "free_credits"
        return found.platform in DATA_RULE_DECIDED
    except Exception:  # an unreadable file, an unknown name: no helper sees the text
        return False
