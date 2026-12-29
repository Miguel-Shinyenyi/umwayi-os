"""G-0387 (the owner, 2026-12-21): a route CLI as an AGENT PLATFORM, like OpenCode and Muse. Pure rules: this module starts no
program and reads no network; `umwayi/agents.py` starts the run.

The route table (`umwayi/routetable.py`) already holds every route CLI as data: its program word, its non interactive words and
its limit patterns. This module adds what a platform run needs on top: the argument list of one run with the CLI's own session
words (one shared session per helper CLI and project, `umwayi/helpersession.py`), the read only or write words of the role, and
how the reply and the session id are read from the output (`umwayi/clisession.py`).

A CLI in `BUILT` is proven: one real smoke on the Mac gave a verdict line through its own reader (G-0388). A CLI in `TRIAL` (G-0391,
the owner, 2026-12-21: "you cannot create agents from amp, grok, cursor?") has a session shape and the words of its own `--help`, but no
proof yet: it may start, and a failure is logged as a queue row and shuffles the seat. A CLI with no session shape (auggie, qwen) is
declared and refused with `NO_SHAPE`. A role that cannot be made read only (`NO_READ_ONLY`: amp, hermes) is refused as a reader with
a fixed word; a builder of the same CLI may run. Nothing is half wired.

A route run is cooperative: no hook runs inside the CLI. A reader (judge, guide, tester) is started with the CLI's own words that
deny tools; a builder gets the write words only when its agent row says `writes: true`. See docs/helper-sessions.md."""
from __future__ import annotations

import os
import re

from umwayi import clisession
from umwayi import routetable

BUILT = ("copilot", "codex", "droid", "vibe", "antigravity")  # G-0388: each passed one real smoke on the Mac (a verdict line through its own reader)
TRIAL = ("cursor", "grok", "hermes", "bedrock", "bedrock-aider")  # G-0548: Bedrock is a trial route (a failure is logged and shuffled), no session shape: FILE_PROMPT. G-0391: a shape and the words of the CLI's own --help, not proven yet (G-0398: amp, gemini, kimi left, see FREE_RULE)
# G-0398 (Q-1163): the Mac test of 2026-12-21 showed three CLIs that cannot run on the free rule. They stay declared, a start is refused
# with the fixed words `not usable on the free rule (REASON)`, and the reason is one fact of that test, never a guess.
FREE_RULE = {"amp": "needs paid credits", "kimi": "no read only turn", "gemini": "client retired for individuals"}
NO_READ_ONLY = ("amp", "hermes", "bedrock-aider")  # G-0557: Aider edits files, so only a builder may start it  # their --help has no word that makes a run read only: only a builder (writes: true) may start
# G-0451 (hermes as a reader, owner 2026-12-22): `hermes chat --help` has `-t TOOLSETS` and `hermes tools list` names the toolsets (terminal, file,
# code_execution, browser, web, vision, skills, todo, memory ...). `file` holds reads and writes together and `terminal` and `code_execution`
# run commands, so a toolset list without them could stop writes but would also stop reading the repo, and what a toolset list really
# blocks was NOT proven: that needs a model turn, which needs the real login (a temp HOME cannot start hermes at all: "no dependency
# environment is committed for this install"). So Hermes stays a builder only until a read only word is proven by a real turn.
# G-0467: the real turn was run (`hermes -z PROMPT -t file --ignore-rules --in DIR`): it read the planted file and WROTE a new one. No toolset is read only.
TRIAL_DETAIL = "trial (not proven yet; a failure is logged and shuffled)"
NO_READ_ONLY_WORD = "not built yet (no read only words)"
SKIPPED = ("ollama", "ollama-modal")  # local model servers, not helper CLIs of this kind
NOT_BUILT = "agent: this route CLI is not built as a platform yet. Nothing was started."
NO_SHAPE = "agent: this route CLI is not built as a platform yet (no session shape). Nothing was started."
NOT_BUILT_WORD = "not built yet"
NO_SHAPE_WORD = "not built yet (no session shape)"
# G-0388: why a declared CLI is still refused, one fixed phrase each, from the smoke of 2026-12-21 on the Mac (never from a guess).
WHY_REFUSED = {}  # G-0391: a smoke that failed on the Mac no longer refuses a start; a trial CLI starts and its failure is logged
SHAPE_OF = {"antigravity": "agy"}  # the route name of a CLI whose session shape has another word (`umwayi/clisession.py`)
MAX_REPLY = 64 * 1024

# G-0548: Amazon Bedrock through `aws bedrock-runtime converse` (AWS CLI v2). A FILE_PROMPT route has no session (every call is one Converse
# call, so nothing is resumed) and its prompt never sits on the command line: `agents.py` writes the messages JSON to a private file and the
# argv holds only `file://PATH`. The model id always comes from the agent row (`models:`), never from this module. Text only: the Converse call
# has no tools here, so a builder (`writes: true`) is refused.
FILE_PROMPT = ("bedrock", "bedrock-aider")  # G-0557: the Aider route keeps its prompt in a private file too (aiderbedrock.prepare)
BEDROCK_PROFILE = re.compile(r"[A-Za-z0-9._-]{1,64}")  # G-0553: an AWS profile name
BEDROCK_PROFILE_LINE = "Bedrock: the profile name must be 1 to 64 letters, digits, dash, underscore or dot. Nothing was started."
BEDROCK_REGION = "us-east-1"  # the default; units.yaml `providers.bedrock.region` overrides it (passed as `--region`, never in the environment)
BEDROCK_MAX_TOKENS = 4096  # `--inference-config maxTokens=N`: the longest reply of one call
_REGION = re.compile(r"[a-z]{2}(?:-[a-z]+)+-[0-9]{1,2}")
BEDROCK_ANTHROPIC_LINE = "Bedrock: Anthropic models are not used on this route (Marketplace agreement)"
BEDROCK_NO_MODEL_LINE = "Bedrock: no model id named; list the ids in `models:` of the agent row"
BEDROCK_TEXT_ONLY_LINE = "Bedrock: this route is text only (no tools), so it takes no agent that writes"
BEDROCK_NO_LOGIN_LINE = "Bedrock: no AWS login found, route off"


def aws_login_found(home) -> bool:
    """True when `~/.aws/credentials` or `~/.aws/config` is a regular, non empty file under `home` (`aws configure` wrote it). Only the existence
    and the size are read: no file is opened and no content is read, so no key is touched."""
    import os
    if not isinstance(home, str) or not home:
        return False
    for name in ("credentials", "config"):
        try:
            path = os.path.join(home, ".aws", name)
            if os.path.isfile(path) and not os.path.islink(path) and os.stat(path).st_size > 0:
                return True
        except OSError:
            continue
    return False


# G-0549: the owner's list of Bedrock model families (owner order 2026-12-23: only gpt-oss, Qwen, Kimi, GLM, Gemma, MiniMax, Nova and Ergo, and
# nothing marked Legacy). Source: AWS model cards, read 2026-12-23. Legacy status changes (Kimi K3 went Legacy on 2026-12-16), so recheck before
# a change, per provider: aws bedrock list-foundation-models --by-provider PROVIDER --region us-east-1
#   --query "modelSummaries[].[modelId,modelLifecycle.status]" --output text   (a profile only id, such as global.amazon.ergo-1.0, needs the card).
# An id is compared after one optional `us.`, `global.` or `eu.` profile prefix is cut off, in lower case.
BEDROCK_PROFILE_PREFIXES = ("us.", "global.", "eu.")
BEDROCK_FAMILIES = ("openai.gpt-oss", "qwen.", "moonshot.", "moonshotai.", "zai.", "google.gemma", "minimax.", "amazon.nova", "amazon.ergo")
BEDROCK_LEGACY = frozenset((
    "qwen.qwen3-coder-480b-a35b-v1:0", "qwen.qwen3-coder-30b-a3b-v1:0", "moonshotai.kimi-k2.5", "moonshot.kimi-k2-thinking", "moonshotai.kimi-k3",
    "zai.glm-4.7", "zai.glm-4.7-flash", "zai.glm-5", "zai.glm-5.3", "google.gemma-3-4b-it", "google.gemma-3-12b-it", "google.gemma-3-27b-it",
    "minimax.minimax-m2", "minimax.minimax-m2.1"))
BEDROCK_NOT_CONVERSE = frozenset(("amazon.nova-canvas", "amazon.nova-reel", "amazon.nova-2-sonic", "amazon.nova-2-5-sonic",
                                  "amazon.nova-2-multimodal-embeddings"))
BEDROCK_NOT_TEXT_WORDS = ("embed", "canvas", "reel", "sonic")  # any id with one of these words is no Converse text model
BEDROCK_NOT_LISTED_LINE = "Bedrock: model ID is not in the owner's list (gpt-oss, Qwen, Kimi, GLM, Gemma, MiniMax, Nova, Ergo)"
BEDROCK_LEGACY_LINE = "Bedrock: model ID is marked Legacy or is not a text model on its AWS card"


def bedrock_refused(model):
    """The fixed refusal line for a model id the route does not take, or None. In order: an Anthropic model (`anthropic` or `claude` in it,
    any case; its first call creates an AWS Marketplace agreement that can bill outside the credits, guide G-0376); an id outside the
    owner's families (BEDROCK_FAMILIES); an id on the Legacy set or a model that is no Converse text model."""
    low = model.lower() if isinstance(model, str) else ""
    if "anthropic" in low or "claude" in low:
        return BEDROCK_ANTHROPIC_LINE
    bare = low
    for prefix in BEDROCK_PROFILE_PREFIXES:
        if low.startswith(prefix):
            bare = low[len(prefix):]
            break
    if not bare.startswith(BEDROCK_FAMILIES):
        return BEDROCK_NOT_LISTED_LINE
    if bare in BEDROCK_LEGACY or bare in BEDROCK_NOT_CONVERSE or any(w in bare for w in BEDROCK_NOT_TEXT_WORDS):
        return BEDROCK_LEGACY_LINE
    return None


def bedrock_argv(command_path, model, messages_file, region=None, profile=None) -> list:
    """G-0548: the argument list of one Bedrock Converse call: `aws bedrock-runtime converse --model-id ID --messages file://PATH
    --inference-config maxTokens=N --region R --output json --no-cli-pager`, plus `--profile NAME` when `profile` is a valid name (G-0553). No prompt and no key is in it. `messages_file` is the path of
    the private file that holds `[{"role":"user","content":[{"text":PROMPT}]}]` (`bedrock_messages`). Raises ValueError with a fixed line."""
    if not isinstance(model, str) or not model_word_ok(model):
        raise ValueError(BEDROCK_NO_MODEL_LINE)
    refused = bedrock_refused(model)  # G-0549: the Anthropic line, the owner's families, the Legacy set
    if refused:
        raise ValueError(refused)
    where = region if isinstance(region, str) and _REGION.fullmatch(region) else BEDROCK_REGION
    argv = [command_path, "bedrock-runtime", "converse", "--model-id", model, "--messages", "file://" + str(messages_file),
            "--inference-config", f"maxTokens={BEDROCK_MAX_TOKENS}", "--region", where, "--output", "json", "--no-cli-pager"]
    if profile is not None:  # G-0553: only a valid name, else a fixed line; the name is the only thing printed
        if not isinstance(profile, str) or not BEDROCK_PROFILE.fullmatch(profile):
            raise ValueError(BEDROCK_PROFILE_LINE)
        argv += ["--profile", profile]
    return argv


def bedrock_messages(prompt) -> str:
    """The text of the messages file: one user message with the prompt as one text block (the Converse `messages` shape)."""
    import json
    return json.dumps([{"role": "user", "content": [{"text": prompt if isinstance(prompt, str) else ""}]}])


def bedrock_usage(text):
    """The token counts of a Bedrock reply as {"input": n, "output": n, ...}, or None (`clisession.converse_usage`)."""
    return clisession.converse_usage(text)


def bedrock_input_total(usage) -> int:
    """G-0552: the input tokens that count for spend: inputTokens plus cache read plus cache write plus the unsplit rest of totalTokens,
    all at the input rate (conservative: a cache read is often cheaper, a cache write dearer on some models). 0 for no usage."""
    if not isinstance(usage, dict):
        return 0
    return sum(usage.get(k, 0) for k in ("input", "cache_read", "cache_creation", "unsplit"))

# Words of a copilot run, each one read from `copilot --help` (1.0.128) on 2026-12-21: `--no-ask-user` removes the question form
# (a headless run cannot answer it), `--deny-tool=KIND` is refused whatever allows it, `--allow-tool=KIND` allows a kind without a
# prompt. A reader may not write or run a command; a builder may write and run commands but not push.
_COPILOT_BASE = ("--no-auto-update", "--no-color", "--no-ask-user")
_COPILOT_READ = ("--deny-tool=write", "--deny-tool=shell")
# G-0672 (Q-1314): a tester is a reader that may run the project's named test command and nothing else. `shell_allow` is that one command
# (`UMWAYI_TESTER_SHELL`, set by the goal supervisor for the tester role only). It replaces `--deny-tool=shell` with `--allow-tool=shell(CMD)`;
# `--deny-tool=write` stays, so the tester still writes no file. A command with any other character than the plain ones below is ignored,
# and the reader keeps `--deny-tool=shell`.
_SHELL_ALLOW = re.compile(r"[A-Za-z0-9_./=-]+(?: [A-Za-z0-9_./=-]+){0,5}")
_COPILOT_WRITE = ("--allow-tool=write", "--allow-tool=shell", "--deny-tool=shell(git push)")
# G-0388 (the owner, 2026-12-21: "the other CLIs as well"): the words of the other built CLIs, each from the CLI's own `--help` on this Mac.
#   codex `exec -s read-only|workspace-write`, `--json` prints JSONL (`thread_id`, an `agent_message` item). `exec resume` has no `-s`: a
#     reader resumes its thread (G-0398, the Mac test of 2026-12-21), a builder starts a fresh thread each turn (docs-parts/known-limits).
#   droid `exec` is read only with no flag, `--auto medium` allows development operations, `-o json` prints one object with `result` and
#     `session_id`, `-s ID` continues a session.
#   vibe `--approval-policy ask` (a headless run cannot approve, so no tool call runs) for a reader, `--auto-approve` for a builder,
#     `--output json` prints an array with `sessionId`, `--resume ID` continues.
#   antigravity (the program `agy`) `--mode plan` for a reader, `--mode auto` for a builder, `--output-format json` prints `conversation_id` and `response`,
#     `--conversation ID` continues.
_CODEX_BASE = ("--skip-git-repo-check", "--json", "--color", "never")
_DROID_WRITE = ("--auto", "medium")
_VIBE_BASE = ("--trust",)
_VIBE_READ = ("--approval-policy", "ask")
_VIBE_WRITE = ("--auto-approve",)
# G-0391: the words of the trial CLIs, each from the CLI's own `--help` on this Mac (saved in the clihelp folder), never guessed.
#   amp `-x PROMPT --stream-json` runs one turn; `threads continue ID -x PROMPT --stream-json` resumes; no read only word exists.
#   cursor (the program `agent`) `--mode ask` is read only Q&A, `--force` allows commands, `--trust` skips the workspace question,
#     `-p --output-format json` prints JSON, `--resume ID` continues.
#   gemini `--approval-mode plan` is its read only mode, `--approval-mode yolo` approves every tool, `--skip-trust`, `-p`, `-r latest`.
#   grok `--permission-mode plan` for a reader, `--always-approve` for a builder, `--output-format json`, `-r ID`, `-p`.
#   hermes `chat --oneshot -q PROMPT`, `--yolo` for a builder, `--resume ID`; no read only word exists.
#   kimi `--plan` for a reader, `--yolo` (Ask When Needed) for a builder, `-S ID` resumes, `-p PROMPT`.


# G-0444 (the owner, 2026-12-22: "use the models as they are until usage limit response and switch between them"): a CLI that has
# a model flag in the route table may be given further model words in agents.yaml (`models:`). The first candidate is always the
# CLI's own default (no model flag, as every run is now); a further word is sent only after a usage limit reply of the one before.
MODEL_PLATFORMS = ("codex", "droid", "vibe", "antigravity", "copilot", "cursor", "grok", "hermes", "bedrock", "bedrock-aider")  # G-0557: the Aider route names its models in `models:` like bedrock. G-0448: every route CLI whose own --help names a model flag (`copilot --model`, `agent --model`, `grok -m/--model`, `hermes chat -m/--model`); `amp --help` names none (only --mode), `kimi` is declared and refused (FREE_RULE)
MODEL_WORD_RULE = "1 to 64 letters, digits, '.', '_', ':', '/' or '-', not starting with '-', and not the word default"
_MODEL_WORD = re.compile(r"[A-Za-z0-9._/:][A-Za-z0-9._/:-]{0,63}")


def model_word_ok(word) -> bool:
    """True for a model word that fits the CLI's flag form (a plain id, never a flag, never `default`, which names the CLI's own)."""
    return isinstance(word, str) and word != "default" and _MODEL_WORD.fullmatch(word) is not None


def model_words(cli, model) -> list:
    """The model flag and word of one run: the route table's own flag for the CLI. Nothing for no model (the CLI's own default)."""
    if model is None:
        return []
    route = routetable.get(cli)
    if cli not in MODEL_PLATFORMS or route is None or not route.model_flag or not model_word_ok(model):
        raise ValueError("agent: this route CLI takes no such model word. Nothing was started.")
    return [route.model_flag, model]


def declared() -> tuple:
    """Every route CLI that has a platform name: the route table's names without the local model servers."""
    return tuple(n for n in routetable.names() if n not in SKIPPED)


def status(name) -> str:
    """`built`, `trial` or `refused` (no session shape, or not a route platform)."""
    if name in BUILT:
        return "built"
    if name in TRIAL and has_shape(name) and name not in FREE_RULE:
        return "trial"
    return "refused"


def is_startable(name) -> bool:
    """True for a built CLI and for a trial CLI: both may start. A CLI with no shape never does."""
    return status(name) in ("built", "trial")


def reader_refusal(name):
    """The fixed words of a read only role (judge, guide, tester) that cannot start: a CLI with no read only word, else None."""
    return NO_READ_ONLY_WORD if name in NO_READ_ONLY else None


def has_shape(name) -> bool:
    """True when the CLI has a create and resume shape in `clisession.SHAPES`, or is a FILE_PROMPT route (one call with no session). A CLI
    with none (auggie, qwen) is never built."""
    return isinstance(name, str) and (SHAPE_OF.get(name, name) in clisession.SHAPES or name in FILE_PROMPT)


def refusal(name) -> str:
    """The fixed sentence for a start of a route CLI that is not built: `NO_SHAPE` when it has no session shape, else `NOT_BUILT`."""
    if not has_shape(name):
        return NO_SHAPE
    if name in FREE_RULE:
        return f"agent: this route CLI is not usable on the free rule ({FREE_RULE[name]}). Nothing was started."
    why = WHY_REFUSED.get(name)
    return f"agent: this route CLI is not built as a platform yet ({why}). Nothing was started." if why else NOT_BUILT


def refusal_word(name) -> str:
    """The fixed words of a start that is refused: `not built yet`, with the reason of the smoke when there is one."""
    if not has_shape(name):
        return NO_SHAPE_WORD
    if name in FREE_RULE:
        return f"not usable on the free rule ({FREE_RULE[name]})"
    why = WHY_REFUSED.get(name)
    return f"{NOT_BUILT_WORD} ({why})" if why else NOT_BUILT_WORD


def is_route_platform(name) -> bool:
    return isinstance(name, str) and name in declared()


def is_built(name) -> bool:
    return isinstance(name, str) and name in BUILT


def check_detail(name) -> str:
    """The detail of the `built` check: the fixed words of a start that is allowed (built or trial) or refused."""
    if is_built(name):
        return "a start is allowed"
    if status(name) == "trial":
        return TRIAL_DETAIL
    return refusal_word(name)


def command_of(name):
    """The program word of a route CLI, from the route table, or None."""
    route = routetable.get(name)
    return None if route is None else route.command


def copilot_reader_words(shell_allow=None) -> list:
    """G-0672: the deny words of a Copilot reader; with a plain `shell_allow` command the shell kind is allowed for that command only."""
    if isinstance(shell_allow, str) and _SHELL_ALLOW.fullmatch(shell_allow.strip()):
        return ["--deny-tool=write", f"--allow-tool=shell({shell_allow.strip()})"]
    return list(_COPILOT_READ)


def exec_argv(cli, command_path, prompt, session_id=None, resume=False, write=False, model=None, messages_file=None, region=None, profile=None,
              shell_allow=None) -> list:
    """The argument list of one run of a BUILT CLI, the prompt last (the caller passes `skip=len(argv) - 1` to the flag guard).
    `session_id` is the id the CLI printed in its first turn (never one of ours); `resume` says to continue it. A reader gets the
    deny words, a builder the write words. Raises ValueError for a CLI that is not built."""
    if not is_startable(cli):
        raise ValueError(refusal(cli))
    if not write and reader_refusal(cli):
        raise ValueError(f"agent: this route CLI is not built as a platform yet (no read only words). Nothing was started.")
    if cli == "bedrock":  # G-0548: the prompt is in the file `messages_file`, never in the list; a placeholder shows the shape of a preview
        if write:
            raise ValueError(BEDROCK_TEXT_ONLY_LINE)
        return bedrock_argv(command_path, model, messages_file or "PROMPT-FILE", region, profile)
    if cli == "bedrock-aider":  # G-0557: the prompt is in the private file next to `messages_file` (aiderbedrock.prepare), never in the list
        from umwayi import aiderbedrock  # late: aiderbedrock reads this module
        return aiderbedrock.argv(command_path, os.path.dirname(str(messages_file)) if messages_file else "PRIVATE-DIR", model)
    usable = resume and isinstance(session_id, str) and clisession.valid_id(session_id, SHAPE_OF.get(cli, cli))
    mwords = model_words(cli, model)  # G-0444: empty for the CLI's own model
    if mwords and cli == "codex":
        usable = False  # `exec resume` has no model word in the help read so far: a run with a named model starts a fresh thread
    if cli == "copilot":
        words = list(_COPILOT_BASE) + (list(_COPILOT_WRITE) if write else copilot_reader_words(shell_allow))
        words += ["--output-format", "json"]
        if usable:
            words += ["--resume", session_id]
        return [command_path] + words + ["-p", prompt]
    if cli == "codex":
        # G-0398 (Q-1164): `exec resume` has no sandbox word, but the Mac test of 2026-12-21 resumed a read only thread with none
        # (codex 0.178.0). Only a READER resumes: a builder thread has a write sandbox, so a builder starts a fresh thread each turn.
        if usable and not write:
            return [command_path, "exec", "resume", *clisession.CODEX_APPROVAL, "--skip-git-repo-check", "--json", session_id, prompt]
        return [command_path, "exec"] + list(clisession.CODEX_APPROVAL) + mwords + list(_CODEX_BASE) + ["-s", "workspace-write" if write else "read-only", prompt]
    if cli == "droid":
        words = ["exec"] + mwords + ["-o", "json"] + (list(_DROID_WRITE) if write else [])
        if usable:
            words += ["-s", session_id]
        return [command_path] + words + [prompt]
    if cli == "vibe":
        # E37-08 (E36-05, e2e 37): `--output json` of a resumed session prints the WHOLE history; past the 1 MiB that a run keeps, the
        # reply (the last message) is cut off and the last whole message left was an earlier vote (`wrong_nonce`). `--output streaming`
        # prints this turn's messages only, one JSON object per line (read on the Mac, vibe 2026-12-26: 1820 bytes against a growing array).
        words = list(_VIBE_BASE) + list(_VIBE_WRITE if write else _VIBE_READ) + ["--output", "streaming" if usable else "json"] + mwords
        if usable:
            words += ["--resume", session_id]
        return [command_path] + words + ["-p", prompt]
    if cli == "antigravity":  # the program is `agy`; its session shape word is `agy`
        words = ["--mode", "auto" if write else "plan", "--output-format", "json"] + mwords
        if usable:
            words += ["--conversation", session_id]
        return [command_path] + words + ["-p", prompt]
    if cli == "amp":  # no read only word: the caller refused a reader above
        if usable:
            return [command_path, "threads", "continue", session_id, "-x", prompt, "--stream-json"]
        return [command_path, "-x", prompt, "--stream-json"]
    if cli == "cursor":  # the program `agent`
        words = ["--trust", "--force" if write else "--mode"] + ([] if write else ["ask"]) + ["-p", prompt, "--output-format", "json"]
        if usable:
            words += ["--resume", session_id]
        return [command_path] + words
    if cli == "gemini":
        words = ["--skip-trust", "--approval-mode", "yolo" if write else "plan"]
        if usable:
            words += ["-r", "latest"]
        return [command_path] + words + ["-p", prompt]
    if cli == "grok":
        words = ["--output-format", "json"] + (["--always-approve"] if write else ["--permission-mode", "plan"])
        if usable:
            words += ["-r", session_id]
        return [command_path] + words + ["-p", prompt]
    if cli == "hermes":  # no read only word: the caller refused a reader above
        return [command_path, "chat", "--oneshot", "--yolo"] + (["--resume", session_id] if usable else []) + ["-q", prompt]
    if cli == "kimi":
        words = ["--yolo"] if write else ["--plan"]
        if usable:
            words += ["-S", session_id]
        return [command_path] + words + ["-p", prompt]
    raise ValueError(NOT_BUILT)


def reply_text(cli, stdout):
    """The reply of a run as plain text, or None when the output has no reply field (copilot: `data.content` of the last
    `assistant.message` line). The echo of the prompt never counts."""
    if not isinstance(stdout, str):
        return None
    text = clisession.answer_text(SHAPE_OF.get(cli, cli), stdout[:clisession.ANSWER_MAX])
    if text is not None and not any(ln.startswith("UMWAYI-") for ln in text.split("\n")):
        more = clisession.earlier_tagged_lines(SHAPE_OF.get(cli, cli), stdout[:clisession.ANSWER_MAX])  # G-0519: a plan line before a closing message
        if more:
            text = text.rstrip("\n") + "\n" + "\n".join(more)
    return None if text is None else text[:MAX_REPLY]


def session_id(cli, stdout):
    """The session id a run printed, only when it is a whole UUID, else None."""
    return clisession.read_id(SHAPE_OF.get(cli, cli), stdout) if isinstance(stdout, str) else None


def limit_hit(cli, text) -> bool:
    """True when the output holds one of the route's own limit patterns. Never raises; only a yes or no leaves."""
    route = routetable.get(cli)
    if route is None or not isinstance(text, str):
        return False
    from umwayi import failcause
    if failcause.APPROVAL_WORDS.search(text[:clisession.MAX_TEXT]):
        return False  # Q-1875: a run set to ask a person for approval is a setting, not a usage limit
    for pattern in route.limit_patterns:
        try:
            if re.search(pattern, text[:clisession.MAX_TEXT]):
                return True
        except re.error:
            continue
    return False
