# UI workflow with free design tools

## Purpose

This page is the design of a UI workflow for umwayi-os. A goal of kind `ui` goes through the same goal creation path
([goals](goals.md)) and the same shadow mode path (`deploy/shadow.py`) as any other goal. Five free design tools join as extra
helpers, and only as design tools: they make designs so that the real builder helpers build better UIs. Nothing here is built. This page comes first, with no code, so the owner can read it before any tool
is called.

The vendor facts below come from the owner's notes on free design tools (a file that is not in this repo). The guide did not
verify them. Every vendor number on this page is **unverified**. Check each one against the vendor page named beside it before
any code relies on it.

## Current state

### What is built and what is not

Nothing in this design is built. There is no kind `ui`, no acceptance list, no design tool helper, no wrapper and no check
script. No real tool has been called. This page is the only new file. The existing parts it reuses are built and are named
where they are used.

Not in scope: slides. Gamma makes slides only, so it is out of scope for UI work and is not used.

### Where each tool fits

The numbers come from the owner's reference file `free-design-mcp-cli-guide.md` (read 2026-12-19). They are not checked against the
vendor pages, so they stay **unverified**. Page to check: the vendor's own pricing or limits page, named in the last column.

| Tool | Endpoint | Makes (design material only) | Sign in | Free allowance (owner's file) | Page to check |
| --- | --- | --- | --- | --- | --- |
| Google Stitch | `stitch.googleapis.com/mcp` | screens, variants, HTML and CSS, styles | API key in the `X-Goog-Api-Key` header, or a Google Cloud token | a daily pool, renews at 00:00 UTC | Google's Stitch documentation |
| Vercel v0 | `v0.app/api/mcp` | one React component, a preview to look at | browser OAuth | 5 dollar starter credit, 7 messages a day, never refills | v0 pricing page |
| Lovable | `mcp.lovable.dev` | a prototype to look at | browser OAuth, no API keys | 5 build credits a day, 30 a month; reading tools are free | Lovable pricing page |
| Canva | `mcp.canva.com/mcp` | image assets | browser OAuth | a limited AI quota; 20 generation or export calls a minute | Canva's developer documentation |
| Gamma | `mcp.gamma.app/mcp` | slides only | browser OAuth | 400 signup credits | out of scope, not used |

Lovable hosting on `lovable.app` and the v0 preview link are publishing. They are never used (see "Never call a publish action").

### How a design tool joins: an MCP server on a helper we already have

None of the five tools is a CLI. Each is a remote MCP server. The owner's file shows how a CLI helper takes one: Claude Code with
`claude mcp add --transport http NAME URL`, Codex CLI with an `[mcp_servers.NAME]` block, and a JSON `mcpServers` block for the
other CLIs (and `mcp-remote` as a bridge for a CLI without remote HTTP). So a design tool is **not a new helper**. It is an MCP
server added to the config of a helper that is already signed in, and that helper calls it. The helper's session, orientation,
seat and hand over are the ones it already has. No wrapper is needed. Which of our helpers can take a remote MCP server, and how
each is told to use one only for design, is **open** and is read from each CLI's own help, not assumed.

Each tool is a design helper for a goal of kind `ui`, and nothing else (owner, 2026-12-19). It makes design material: screens,
variants, a component sketch, image assets, a prototype to look at. The real builder helpers read that material and write the
UI code in the project, as they write any code. A design tool is not used to build, host, deploy or publish an app, and it
never judges a design.

### Goal creation: kind `ui` and its acceptance list

A goal of kind `ui` is made by the same path as other goals: the panel talk fixes the goal, the plan names the tasks, the
checks are written before the build (see [goals](goals.md)). The one addition is an **acceptance list**, written at creation
and kept with the goal. It is the list the build is tested against. It holds, for each screen:

- the screen name and what it must show;
- the widths 360, 768 and 1280 pixels;
- light and dark;
- text contrast (the accessibility scan sets the bar);
- a label for every control and image;
- the tab order.

The list is plain text with one line per item, so it can be parsed and counted. A goal of kind `ui` without a list is refused
at creation, as a goal without checks is today.

Finish the copy and the acceptance list on this machine first. A generation spends the tool's credits, so a bad brief wastes
them.

### Judges

The two panel judges stay the existing CLI helpers (they may call a design tool; see "One registry for every CLI and the panel") (the panel in `umwayi/panel.py`). They are not the design tools. A tool that
made a screen must not vote on it.

The judges are given data, not the tool's opinion: screenshots and the output of the checks. The checks run on this machine:
Playwright screenshots at 360, 768 and 1280 pixels in light and dark, and an accessibility scan. The check output is data the
judges read. It is labelled as data in the prompt, as the panel already does for a diff (`data_block` and `judge_prompt` in
`deploy/shadow.py`).

### Shadow mode

The same path as any shadow run (`deploy/shadow.py`). One JSONL run record per task (`append_run_record` in
`deploy/shadow_report.py`) with these keys added for a `ui` goal: the tool name, the credits spent as the tool reports them, the
checks and their results, and the votes. Nothing is merged. Nothing is published.

**Never call a publish action.** Lovable hosting on a `lovable.app` address counts as publishing. So does any share link that
makes a design public. The helper's brief says so, and the call list of each helper holds no publish action.

### One registry for every CLI and the panel

The design tools are added once, in one place, and every CLI helper can use them. They are not added to one CLI such as Claude Code.

- **One registry.** One public table holds the name, the endpoint and the sign in kind of each tool (the table above is its source). It
  holds no key and no token. Nothing in it is private, so it may live in the repo.
- **One renderer per CLI format.** umwayi writes each helper's own MCP config from that table, in the format that helper reads.
  From the owner's file there are three formats: the `claude mcp add --transport http NAME URL` command, a Codex `[mcp_servers.NAME]`
  TOML block, and a JSON `mcpServers` block (Gemini CLI, Antigravity, Cursor, VS Code style), with `mcp-remote` as a bridge for a CLI
  that cannot speak remote HTTP. The format of every other helper we run (Muse, OpenCode, Kiro, Copilot, Kimi, Amp, Droid, Vibe, Agy)
  is **open** and is read from that CLI's own help, never guessed. A helper whose help shows no way to add an MCP server is listed
  as not able to use the tools, and the others go on.
- **Where the config goes.** Into the helper's own config location inside the project's home or login folder, the same place the
  sign in copy uses ([modal deploy](modal-deploy.md)). It is machine local and is never committed. A token in a CLI's MCP config is
  never printed and never read by umwayi.
- **The panel has access too.** The panel's judges and the guide are CLI helpers, so they get the same registry through the same
  renderer. They may call a design tool, for example to look at a design or to ask for a variant. One rule stays: **a design tool's
  own output is never a vote.** A tool that made a screen does not judge it, and a judge decides from the screenshots and the check
  output as data. The panel reaches the tools as helpers do, so the same data rule, the same go rule and the same never-publish rule
  apply to it.
- **No new helper and no wrapper.** The helper's session, orientation, seat and hand over are the ones it already has.

### Sign in

A design tool is signed in the way the other helpers are: through its signed in CLI and the login copy to the project login
folder (`LOGIN_PATHS` and the `LOGIN_FILES` allowlist in `deploy/snapshot.py`, and [modal deploy](modal-deploy.md)). The owner
types the sign in. No API key is used by default.

Four of the five tools use a browser sign in (OAuth) by the notes. A Modal worker cannot do a browser sign in. So the first
lane is the owner's machine, with the sign in typed by the owner. Whether a copied login folder keeps a design tool signed in
on Modal is **unverified** for every tool.

Stitch is the first lane and the one tool that signs in with an API key: the owner creates the key and keeps it in their own shell (the Keychain on the Mac, a private file in the Modal shell), we never read it, no Secret holds it, and builders and the panel do not get it. The other four sign in through the browser. The "no API key by default" rule means no key is read or passed on by our code, and that holds for Stitch too.

### Limited credits

A tool that has run out of credits has hit a usage limit of that helper. The existing usage limit path handles it. umwayi
makes no per tool budget row and no cap of its own for a design tool.

- The loop recognises a usage limit by a line the helper prints (`seen` in `umwayi/usagepause.py`). It waits for the reset, or
  swaps the seat to the next free helper ([builder seats](builder-seats.md)).
- The next helper gets the hand over: the notes, the code map slice, the diff so far and the task
  ([builder seats](builder-seats.md), "Hand over").
- A swap is triggered only by a usage limit. Never by umwayi units or caps.

What the path needs from a design tool: it must print a line that `usagepause.seen` recognises (for example `usage limit
reached` or `you're out of usage`). Whether each tool prints such a line is **open** and is to be checked per tool with a real
call. Do not assume it. A tool that prints no such line will look like a failed run, not a limit.

### Sessions

One session per helper and project ([helper sessions](helper-sessions.md)) applies as it does today: a design tool is an MCP server on a helper, so it adds no session of its own.

### Data rule

Design tools are third party. They get only public umwayi-os content and the task text. The rule is the one orientation uses
(`reads_user_text` in `umwayi/datarule.py`, and [helper orientation](helper-orientation.md)). No personal text, no owner
files, no employer or customer data, and no company name from the blocklist is in any prompt. A task that reads user text is
not sent to a design tool.

### Go rule

The owner says go before any real tool call, as for Modal. Until then every test uses a fake tool.

### What is built, and what is not

Built, with fakes only (`tests/test_g0342_ui_workflow.py`):

- `umwayi/designtools.py`: the public registry (five tools, Gamma off), the argument list or text that adds a tool to a helper
  (`add_argv`, `render_claude`, `render_codex`, `render_json`, `render_bridge`), `config_target`, and `check_publish`. They
  return text or argument lists and write no file.
- `umwayi/uigoal.py`: the acceptance list parse and render. A goal has no `kind` field, so a UI goal is marked the way a
  module row is: its text starts with `UI:`.
- `umwayi/designrun.py`: the run record (never published, never a vote by a tool) and `prompt_for_tool`, the one door for text
  that goes to a tool (data rule, scrub, the owner's blocklist, no personal file).

Each CLI's own help (read 2026-12-19, help text only) shows how it adds a remote server by URL. `FORMATS` marks it, and
`FLAGS` quotes the line:

| Helper | How a tool is added | Help line |
| --- | --- | --- |
| claude-code | add | `claude mcp add --transport http NAME URL` |
| codex | add | `codex mcp add <NAME> --url <URL>` |
| copilot | add | `copilot mcp add --transport http <name> <url>` |
| opencode | add | `opencode mcp add <name> --url <URL>` |
| muse | add | `muse mcp add <name> --url <URL>` |
| kiro | add | `kiro-cli mcp add --name <NAME> --url <URL>` |
| amp | add | `amp mcp add <name> <url>` |
| droid | add | `droid mcp add --type http <name> <url>` |
| vibe | add | `vibe mcp add <name> --url <URL> --transport http` |
| agy | add | `antigravity mcp add --type http <name> <url>` (flags before the name) |
| kimi | none | `kimi mcp` answers `unknown command 'mcp'`, so no design tool |

Not built: no real tool call, no goal runner that uses a design tool, no write of any helper's config, no check script for
screenshots or accessibility. The `add` argument lists are from help text and have not been run. **Nothing calls this code yet.**

The two next parts, in this order. First the **local check runner**: Playwright screenshots at 360, 768 and 1280 pixels and an
accessibility scan, whose output is data the judges read (the judges need it before anything else). Then the step that **wires
goal creation to the acceptance list**: a goal whose text starts with `UI:` gets the list written at creation. Neither is built.

Which helpers have a signed in design tool is recorded and read by `umwayi agent caps`: see [helper capabilities](helper-capabilities.md).

## Decisions log

- 2026-12-19, recommended by the guide, owner decision open (no queue row records a yes; the owner did decline a guarded `STITCH_ACCESS` Secret): the Stitch key stays in the owner's own shell (the Keychain on the Mac, a private file in the Modal shell), not
  in a Modal Secret, and builders and the panel do not get it. Stitch is the first lane. The guide's G-0333 point on this wording
  is answered by the one sentence under Sign in.
- 2026-12-19, guide (G-0333): the publish check matches whole words, so `link` and `public` pass and `publish_site`, `deploy`
  and `share_link` refuse; the text gate is tested with the real blocklist and the real data rule; the check runner comes
  first, then the wiring of the `UI:` start.
- 2026-12-19, builder: the code is a library with fakes only. A UI goal is marked by the `UI:` start of its text because a goal
  has no kind field. Every helper whose own help shows a way to add a remote server gets `add`; kimi gets none and is never guessed.
- 2026-12-19, guide (G-0329): design a UI workflow on the goal creation path and the shadow mode path, with five free design
  tools as extra helpers, page first and no code.
- 2026-12-19, owner: the limits the guide named are already handled. Sign in uses the signed in CLI and the login copy. Limited
  credits are a usage limit, handled by the existing usage limit path. So there are no per tool budget rows and no separate
  sign in design.
- 2026-12-19, owner: the UI tools are used only as design tools, so that the builders build better UIs. They do not build,
  host or publish anything.
- 2026-12-19, owner: the design tools are added in a way every CLI can use, not to one CLI, and the panel has access to them. The
  rule that a design tool's own output is never a vote stays.
- 2026-12-19, guide: the judges stay CLI helpers. A design tool never judges.
- 2026-12-19, guide: Gamma is out of scope for UI.

## Open questions

- Which tools print a usage limit line that `usagepause.seen` recognises? Only a real call shows it.
- Does a copied login folder keep each design tool signed in on Modal? Unverified for all five.
- Which of our helpers can take a remote MCP server, and how is each told to use it for design only? Read from each CLI's help.
- A tool's own credit limit is an error inside the helper's run, not a model usage limit. Does the helper print a line that `usagepause.seen` recognises? Only a real call shows it.
- Every vendor number on this page comes from the owner's file and is to be checked against the vendor page before use.
- Stitch is the first lane (recommended by the guide, owner decision open): its key stays in the owner's own shell. Which OAuth tool goes second, on the owner's machine, is for the owner.
