"""G-0385 (Q-1129, owner 2026-12-20): what each judge of a panel vote did, said in the driver's log.

In full run 4 the vote on the plan of goal G-M0006 ended `judge_silent` and the log held no reason and nothing about the other
judge. This wraps the judge run callable the caller hands to `deploy/panelstep.py` and prints one fixed line per judge call and one
line per vote. It prints facts and fixed words only: never the reply, never a key, token or account. It changes no verdict:
the wrapper returns what the inner call returned and re-raises what it raised, unchanged.

Per judge: `Panel judge NAME: answered with a verdict (accept, ok).` or
`Panel judge NAME: no verdict line (reply N chars, took S s, exit E, run WHY, limit words: yes|no, error class CLASS), why WORD.`
(G-0425: a bad exit adds `exit class WORD` of `verdictwhy.EXIT_CLASSES`; exit 2 of a passable class is asked once more.)
(G-0415: WORD is the first check of the verdict format that the reply failed, from `umwayi/verdictwhy.py`; never any reply text.)
G-0415: a judge that ran to the end with exit 0, hit no usage limit and still gave no verdict line is asked ONE more time, in the
same vote, with the exact line shape appended to the prompt (`Panel judge NAME: asking once more ...`). Every ask is counted.
Per vote: `Panel vote of goal G: A accept (ok), B silent; 2 asks.`
"""
from __future__ import annotations

import re
import time

from deploy import shadow
from umwayi import failurectx, panel, verdictwhy

LINE_UNCLEAR = "gave no verdict line, counted as reject (unclear)"
LINE_READ = "gave no verdict line, read as %s from its words"
_NONCE = re.compile(r"^Nonce: ([0-9a-f]+)\s*$", re.MULTILINE)


def _codes(v) -> str:
    return ", ".join(c for c in getattr(v, "codes", ()) if c in panel.CODES)


class JudgeLog:
    """One instance per vote: `run` is the callable for `panelstep`, `summary` the line after the vote."""

    def __init__(self, out, inner=None, clock=time.monotonic, retry=True):
        self.out, self.inner, self.clock = out, inner, clock
        self.asks, self.last, self.root = 0, {}, None
        self.retry, self.retried, self._again = retry, set(), None  # G-0415: one more ask per silent judge per vote

    def run(self, root, agent, prompt, *args, **kw):
        self._again = None
        text = self._call(root, agent, prompt, *args, **kw)
        again, self._again = self._again, None
        if not (self.retry and again and agent not in self.retried and isinstance(prompt, str)):
            return text
        self.retried.add(agent)
        try:
            found = _NONCE.findall(prompt)
            self.out(f"Panel judge {agent}: asking once more with the verdict line shape (why {again}).")
            return self._call(root, agent, prompt + "\n\n" + verdictwhy.reminder(found[-1]), *args, **kw)
        except Exception:  # noqa: BLE001  the extra ask never loses the first answer: it was a silent one, kept as it was
            return text

    def _call(self, root, agent, prompt, *args, **kw):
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
            v, how = panel.parse_lenient(text, found[-1]) if (found and isinstance(text, str)) else (None, "silent")
            if v is not None and v.verdict in ("accept", "reject") and how == "strict":
                self.last[agent] = v
                codes = _codes(v)
                self.out(f"Panel judge {agent}: answered with a verdict ({v.verdict}{', ' + codes if codes else ''}).")
                return
            limit_text = isinstance(text, str) and any(w in text.lower() for w in shadow.LIMIT_WORDS)
            if v is not None and v.verdict in ("accept", "reject") and not (how == "unclear" and limit_text):
                # G-0441: text with no verdict line is a verdict, not a silent judge; limit words with no verdict stay a LIMIT (below)
                self.last[agent] = v
                self.out(f"Panel judge {agent}: " + (LINE_UNCLEAR if how == "unclear" else LINE_READ % v.verdict))
                if how == "unclear" and self.retry and agent not in self.retried and (note := shadow.last_outcome()) \
                        and note.get("why") == "ran" and note.get("exit") in (0, None) and not fault:
                    self._again = verdictwhy.why_not(text, found[-1]) or "unclear"  # the fixed word of why, as G-0415
                return
            self.last[agent] = None
            note = shadow.last_outcome()
            reply = text if isinstance(text, str) else ""
            limit = bool(note.get("limit")) or any(w in reply.lower() for w in shadow.LIMIT_WORDS)
            code = note.get("exit")
            why = note.get("why") or "none"
            word = verdictwhy.why_not(reply, found[-1]) if found else None  # G-0415: a fixed word, never reply text
            klass = note.get("klass")
            self.out(f"Panel judge {agent}: no verdict line (reply {len(reply)} chars, took {took} s, "
                     f"exit {code if isinstance(code, int) else 'none'}, run {why}, limit words: {'yes' if limit else 'no'}, "
                     f"error class {fault or 'none'}" + (f", exit class {klass}" if klass else "") + ")"
                     + (f", why {word}." if word else "."))
            if word and not fault and not limit and why == "ran" and code in (0, None):
                self._again = word  # G-0415: the run ended well and said nothing usable: one more ask is worth it
            elif not fault and not limit and why == "ran" and code == 2 and klass and klass not in verdictwhy.NO_RETRY:
                self._again = klass  # G-0425 (Q-1188): a bad exit of a kind that can pass (not a sign in, a model or an argument): one more ask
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
