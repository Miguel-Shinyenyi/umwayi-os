"""G-0385 (Q-1129, owner 2026-12-20): what each judge of a panel vote did, said in the driver's log.

In full run 4 the vote on the plan of goal G-M0006 ended `judge_silent` and the log held no reason and nothing about the other
judge. This wraps the judge run callable the caller hands to `deploy/panelstep.py` and prints one fixed line per judge call and one
line per vote. It prints facts and fixed words only: never the reply, never a key, token or account. It changes no verdict:
the wrapper returns what the inner call returned and re-raises what it raised, unchanged.

Per judge: `Panel judge NAME: answered with a verdict (accept, ok).` or
`Panel judge NAME: no verdict line (reply N chars, took S s, exit E, run WHY, limit words: yes|no, error class CLASS).`
Per vote: `Panel vote of goal G: A accept (ok), B silent; 2 asks.`
"""
from __future__ import annotations

import re
import time

from deploy import shadow
from umwayi import failurectx, panel

_NONCE = re.compile(r"^Nonce: ([0-9a-f]+)\s*$", re.MULTILINE)


def _codes(v) -> str:
    return ", ".join(c for c in getattr(v, "codes", ()) if c in panel.CODES)


class JudgeLog:
    """One instance per vote: `run` is the callable for `panelstep`, `summary` the line after the vote."""

    def __init__(self, out, inner=None, clock=time.monotonic):
        self.out, self.inner, self.clock = out, inner, clock
        self.asks, self.last, self.root = 0, {}, None

    def run(self, root, agent, prompt, *args, **kw):
        inner = self.inner or shadow._agent_run
        self.asks += 1
        self.root = root
        shadow.forget_outcome()  # a fixed fact of an earlier run is never read for this one
        start, text, fault = self.clock(), None, None
        try:
            text = inner(root, agent, prompt, *args, **kw)
            return text
        except BaseException as exc:  # noqa: BLE001  said for the line only, then raised unchanged
            fault = type(exc).__name__
            raise
        finally:
            self._say(agent, prompt, text, round(self.clock() - start, 1), fault)

    def _say(self, agent, prompt, text, took, fault) -> None:
        try:
            found = _NONCE.findall(prompt) if isinstance(prompt, str) else []
            v = panel.parse_verdict(text, found[-1]) if (found and isinstance(text, str)) else None
            if v is not None and v.verdict in ("accept", "reject"):
                self.last[agent] = v
                codes = _codes(v)
                self.out(f"Panel judge {agent}: answered with a verdict ({v.verdict}{', ' + codes if codes else ''}).")
                return
            self.last[agent] = None
            note = shadow.last_outcome()
            reply = text if isinstance(text, str) else ""
            limit = bool(note.get("limit")) or any(w in reply.lower() for w in shadow.LIMIT_WORDS)
            code = note.get("exit")
            why = note.get("why") or "none"
            self.out(f"Panel judge {agent}: no verdict line (reply {len(reply)} chars, took {took} s, "
                     f"exit {code if isinstance(code, int) else 'none'}, run {why}, limit words: {'yes' if limit else 'no'}, "
                     f"error class {fault or 'none'}).")
            if self.root is not None:  # G-0400 (Q-1154): the same facts, kept for the next plan and vote
                failurectx.note(self.root, "silent_judge", agent=agent, cls="usage_limit" if limit else "no_answer",
                                code=code if isinstance(code, int) else None, seconds=took, limit=limit)
        except Exception:  # noqa: BLE001  a line about a judge never breaks a vote
            pass

    def summary(self, subject: str) -> None:
        """One line with every judge asked and what each said; nothing when no judge was asked through this wrapper."""
        try:
            if not self.asks:
                return
            parts = []
            for agent, v in self.last.items():
                parts.append(f"{agent} silent" if v is None else f"{agent} {v.verdict} ({_codes(v) or 'no code'})")
            self.out(f"Panel vote of {subject}: {', '.join(parts)}; {self.asks} ask{'s' if self.asks != 1 else ''}.")
        except Exception:  # noqa: BLE001
            pass
