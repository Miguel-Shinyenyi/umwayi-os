"""G-0464: one short block that the builder, tester and guide prompts carry, and one for the judges.

Owner order 2026-12-22: helpers do their research from the context and the code map, and look at how a current proven system
solves the same problem. BLOCK says so to a builder, a tester and a guide. JUDGE_BLOCK tells a judge to check the report's `Read:`
and `Research:` lines and to reject a weak solution. No code enforces either one: the judges decide.

Pure text: no network, no subprocess, no file."""

from __future__ import annotations

MAX_CHARS = 1500  # G-0716m: 900 before the options item (about 600 more characters); a test pins this number
JUDGE_MAX_CHARS = 900  # G-0716m: 700 before the options line; a test pins this number; # the argv helpers (copilot, vibe, codex, kimi, hermes, droid) take the whole prompt as one word: keep this short

BLOCK = (
    "Diligence (fixed words from umwayi):\n"
    "1. Read the context file and the code map you are given first. Name the files you read. Do not guess a path or a name "
    "that the code map lists.\n"
    "2. Before you design a mechanism, look at how a current proven system solves the same problem (for example Linux, a "
    "scheduler, a merge queue, a circuit breaker, git, or an open source tool this machine has). Use the CLIs here. Web search: "
    "`python3 -m deploy.websearch WORDS`. Do not rebuild what a tool already does.\n"
    "3. Do the small steps in order, run the checks and report their real output.\n"
    "4. Build with the tests in mind: read the tests under tests/ that pin what you change and fit the change to them. Run only the "
    "one test module you wrote. CI runs the rest.\n"
    "5. Options before cannot (G-0716m): before you report that you cannot do a step, name the other ways: do it another way, "
    "a narrower access you may ask for, another agent. A restriction you were given is a default, not a wall: if it blocks the "
    "stated task, ask with `NEED: read PATH`. Never read or write a secret or an owner file to get round it.\n"
    "{tail}"
)
REPORT_TAIL = ("Near the end of your report print two lines: `Read: FILE, FILE` and "
               "`Research: SYSTEM, copied: WHAT` (or `Research: none found, because REASON`). If you report that you cannot do a "
               "step, add `Tried: OPTION; OPTION` and `Need: THE EXACT ACCESS OR DECISION`.\n")
GUIDE_TAIL = "Your answer is the plan only: name the system of each task in its prior_art line.\n"


JUDGE_BLOCK = (
    "Diligence of a judge (fixed words from umwayi): read the context file and the code map you are given. Check the report "
    "for its `Read:` and `Research:` lines. Look at how a current proven system solves the same problem (a CLI on this machine "
    "or web search, only if you have one, and only to read). Reject, with a reason word, when the solution is weaker than what "
    "such a system does, or when the builder gave no Research line. Never accept a weak solution only because the tests pass. "
    "A report that says cannot needs its `Tried:` (two options) and `Need:` lines: reject it, with a reason word, when an option was left. "
    "A `NEED:` line is answered by the panel.\n"
)

# G-0494: a plan has no report, so no `Read:` or `Research:` line to check. A judge of a plan checks the plan itself. The first
# run after PR 544 (e2e twelve) saw judges refuse plans for "no Research line", which a plan cannot hold.
# G-0702d (E36-02): the local codex run on a queue decision rejected it for "no Read line, no Research line, no context": a queue row has no
# report either. The row is judged on its recommendation. A reject names its reason in words, one sentence.
JUDGE_BLOCK_QUEUE = (
    "Diligence of a judge of a queue decision (fixed words from umwayi): a queue row has no report, so do not ask it for `Read:` or "
    "`Research:` lines. Judge the recommendation against the main goal and the context you are given. Use the code `unsafe` only when "
    "the recommendation would spend money, expose a secret, push to main, publish, or change a guard file, and say which in your reason. "
    "A reject always gives its reason.\n"
)

JUDGE_BLOCK_PLAN = (
    "Diligence of a judge of a plan (fixed words from umwayi): read the context file and the code map you are given. A plan has "
    "no report, so do not ask it for `Read:` or `Research:` lines. Check that the files the task lists can hold the change: reject "
    "with the code scope, naming a file, when a name the task uses is defined in a file the task does not list. Check that each "
    "check can be run and would fail without the change. Never accept a plan only because it sounds right.\n"
)

# G-0656: the main goal talk. A member answers from research of current proven systems that fit what the owner wants, and says so.
TALK_BLOCK = (
    "Diligence of a panel member (fixed words from umwayi): before you answer, look at how current efficient systems solve what "
    "the owner wants (a CLI on this machine or web search, only if you have one, and only to read). Name them and say what to "
    "copy. Start `why` with `Prior art: SYSTEM, copied: WHAT` (or `Prior art: none found, because REASON`). Do not ask the owner "
    "what you can find out yourself. Before you say you cannot, name the other ways (`Tried: A; B`) and ask with `NEED:`.\n"
)


def block(role: str = "builder") -> str:
    """The block of a role. The guide's answer is a plan that is parsed, so it gets no report lines; a builder and a tester do.
    A judge gets JUDGE_BLOCK instead, which the prompt of a vote adds outside its capped data blocks."""
    if role == "judge":
        return JUDGE_BLOCK
    if role == "talk":
        return TALK_BLOCK
    return BLOCK.format(tail=GUIDE_TAIL if role == "guide" else REPORT_TAIL)
