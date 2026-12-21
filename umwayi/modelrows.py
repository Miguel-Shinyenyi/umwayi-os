"""G-0373 (M2 of the CLI audit, owner 2026-12-20): a CLI with several models is handled the way OpenCode is: each model is its
own row. A row is probed alone with the CLI's own model flag, shown alone in the shuffle line, and a model that fails drops its
row, never the CLI. Pure rules; it starts no program (`deploy/container.py` runs the turns).

Lists: the ids each CLI printed from its own list command on 2026-12-20 (`opencode models`, `grok models`, `agy models`,
`codex debug models`, all readable signed out). droid lists about 45 ids in its help and is not probed model by model (the cap).
Free: `FREE_MARKS` is the DATA the owner edits to confirm which model costs nothing on the owner's plan. Every model starts as
`unconfirmed`. A model is on a free route, and may be shown private text, only when its mark is `free`; the help texts mark no
model free, and the `-free` ending of an opencode id is a name, not a fact.

One row costs one model request of the owner's subscription (outside the budget cap), at most TRIES_PER_DAY a day."""
from __future__ import annotations

import re

MODELS = {
    "opencode": ("opencode/big-pickle", "opencode/deepseek-v4.1-flash-free", "opencode/flint-v1.1-free", "opencode/hy4-flash-free",
                 "opencode/iceman-free", "opencode/mimo-v2.6-flash-free", "opencode/muse-ember-1.1-free",
                 "opencode/nemotron-3.5-lightning-free", "opencode/nemotron-3.5-super-vl-free", "opencode/subq-savant-1.4-free"),
    "grok": ("grok-4.7",),  # `grok models` printed one model on Modal, 2026-12-21
    "agy": ("gemini-4-hydrogen-medium", "gemini-4-hydrogen-low", "gemini-4-hydrogen-high", "gemini-4-hydrogen-xhigh",
            "gemini-helium-medium", "gemini-helium-low", "gemini-helium-high", "gemini-helium-xhigh"),
    "codex": ("gpt-6.3-astra", "gpt-6.2-sol", "gpt-6.2-astra", "gpt-6-astra", "gpt-6.1-sol", "gpt-6.1-terra", "gpt-6-sol",
              "gpt-6-luna", "gpt-5.6-sol", "gpt-5.6-terra", "gpt-5.6-luna", "gpt-5.5"),
}
ORDER = ("opencode", "grok", "agy", "codex")
MODEL_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._/:-]{0,63}")
FREE, UNCONFIRMED = "free", "unconfirmed"
# The owner's data: set a model to "free" here once the plan is read. Nothing is `free` yet.
FREE_MARKS = {}
# G-0380 (Q-1084): the owner's data too. Models that Modal run 4 (2026-12-20) refused with `The 'X' model is not supported when
# using Codex with a ChatGPT account`. They are not probed again until the owner removes the word (a new plan may allow them).
UNSUPPORTED_WHY = "not supported with this account"
UNSUPPORTED = frozenset("codex:" + m for m in ("gpt-6.3-astra", "gpt-6.2-sol", "gpt-6.2-astra", "gpt-6-astra", "gpt-6.1-sol",
                                              "gpt-6.1-terra", "gpt-6-sol", "gpt-5.6-sol", "gpt-5.5"))
MAX_ROWS_PER_SLICE = 12  # a normal run; an only-this run probes every row (G-0378)
CAP_WHY, SHARE_WHY = "the row cap is used", "the slice share is used"
TRIES_PER_DAY = 2
PROBE_LINE = "Model probe: %s works (free: %s)"
FAILED_LINE = "Model probe: %s did not work (%s)"
SKIP_LINE = "Model probe: %s skipped (%s)"
REASON_LINE = "Model probe: %s first turn failed (%s)"  # G-0374: exit code and one scrubbed line
LIST_LINE = "Model rows: %s"


def row_name(cli, model) -> str:
    return "%s:%s" % (cli, model)


def mark(cli, model) -> str:
    """`free` only when the owner marked the model so, else `unconfirmed`."""
    return FREE if FREE_MARKS.get(row_name(cli, model)) == FREE else UNCONFIRMED


def on_free_route(cli, model) -> bool:
    """A model may be used on a free route, and may be shown private text, only when its mark is `free`."""
    return mark(cli, model) == FREE


def parse_opencode_models(text) -> tuple:
    """The `opencode/...` ids a listing printed, each checked as a plain id; the static list when none is found."""
    found = []
    for line in (text or "")[:16 * 1024].splitlines():
        word = line.strip().split(" ")[0]
        if word.startswith("opencode/") and MODEL_RE.fullmatch(word) and word not in found:
            found.append(word)
    return tuple(found) or MODELS["opencode"]


def rows(cli, listing=None) -> tuple:
    """The model ids of a CLI, in probe order: its listing (opencode) or the static list; () for a CLI without rows."""
    if cli == "opencode":
        return parse_opencode_models(listing) if listing else MODELS["opencode"]
    return MODELS.get(cli, ())


def turn_argv(cli, found, model, prompt) -> list:
    """One read only turn of one model, in the CLI's own model flag. Never a write or auto approve word."""
    if not MODEL_RE.fullmatch(model or ""):
        raise ValueError("not a plain model id")
    if cli == "opencode":
        return [found, "run", "--standalone", "-m", model, prompt]
    if cli == "grok":
        return [found, "--output-format", "json", "--permission-mode", "plan", "-m", model, "-p", prompt]
    if cli == "agy":
        return [found, "--mode", "plan", "--model", model, "-p", prompt]  # G-0375: plan mode, that it is read only is unverified (G-0376)
    if cli == "codex":
        return [found, "exec", "--skip-git-repo-check", "--ephemeral", "--color", "never", "-m", model, prompt]
    raise ValueError("no model rows for this CLI")


JSON_TURNS = ("grok",)


def rotate(pairs, day) -> list:
    """G-0374 (Q-1050): the probe order of the rows, moved on by the UTC day number so that the 12 rows of a slice are not always
    the first 12 and every row is reached over the days. `day` is `YYYY-MM-DD`; a day that is not one gives the order unchanged."""
    import datetime
    pairs = list(pairs)
    if not pairs:
        return pairs
    try:
        shift = datetime.date.fromisoformat(day).toordinal() % len(pairs)
    except (TypeError, ValueError):
        shift = 0
    return pairs[shift:] + pairs[:shift]


def interleave(pairs, day) -> list:
    """G-0378 (Q-1071): the probe order of the rows with the CLIs taking turns, so every CLI gets rows first even when a row cap
    stops the slice early: each CLI's own rows are moved on by the UTC day (`rotate`), then one row of each CLI in `ORDER` in
    turn. The same rows as `pairs`, only the order differs."""
    groups = {}
    for cli, model in pairs:
        groups.setdefault(cli, []).append((cli, model))
    queues = [rotate(groups[cli], day) for cli in ORDER if cli in groups]
    queues += [rotate(rows, day) for cli, rows in groups.items() if cli not in ORDER]
    out = []
    for step in range(max((len(q) for q in queues), default=0)):
        out += [q[step] for q in queues if step < len(q)]
    return out


def summary(worked) -> str:
    """The one line of working rows with their free mark, or `none`."""
    return LIST_LINE % (", ".join("%s (free: %s)" % (r, mark(*r.split(":", 1))) for r in worked) or "none")
