# Research behind G-0689d (open source data rule and the Gemini CLI install)

## Purpose

Two owner orders of 2026-12-26. First: the projects are open source, so "the provider may train on what is sent" stops withholding the main goal or a user's text on a public root. Second: e2e34 said `gemini is not installed in this image: its agents are marked not_installed`, so the Modal image gets Gemini CLI.

## Current state

- `umwayi/datarule.py` `reads_user_text` returns True for every known agent when `units.yaml` of the root has `public: true` (read through `units.load(...).public`, `umwayi/units.py:204`). A non public root keeps the old rule exactly: the signed out free OpenCode route is out, a `free_credits` provider (Muse) is out, a platform with no `providers` row is out unless it is in `DATA_RULE_DECIDED`. An unknown helper, an unreadable agents file or an invalid units file is out in every root (the `except` returns False).
- The image installs helpers from `EXTRA_HELPERS` in `deploy/modal_projects.py` as `npm install --global PKG@VERSION`. Gemini CLI was in no list; `deploy/container.py` already counts `gemini` (`COUNT_CLIS`) and marks the agents of a missing CLI `not_installed` (G-0679a). Gemini is now the last entry of `EXTRA_HELPERS`: `@google/gemini-cli` `0.74.1`, the `latest` tag of `https://registry.npmjs.org/@google/gemini-cli/latest` read 2026-12-26 (node `>=20`; the image has Node 24). Adding it last keeps the layers of the other helpers in order.
- Local install check on this Mac (read only, `which` for each name of `clienable.CLIS`, no sign in, no network). Found: claude, muse, opencode, codex, copilot, kimi, amp, droid, vibe, agy, grok, gemini, hermes. Cursor installs as `agent` and `cursor-agent`: both found (`agent` in `~/.local/bin`, `cursor-agent` in `/opt/homebrew/bin`), the word `cursor` itself is not a program. Not found: `bedrock`, `bedrock-opencode`, `bedrock-aider` (these are route names, not programs; `aider` and `aws` are also not on this Mac). So Gemini CLI is installed on the Mac, which matches the image gap.
- Tests: `tests/test_g0689d_open_source_gemini.py`. Pins changed on purpose: `tests/test_g0306_fixes.py` (planted root is non public by default, one public test replaces "public does not lift"), `tests/test_g0307_fixes.py` (the rule is asked of a non public copy of the repo units file), `tests/test_g0576_bedrock_roles.py`, `tests/test_g0304_deploy.py` and `tests/test_g0304_logins.py` (Gemini in the package list, 16 install lines).
- Docs fixed in place: `docs/builder-seats.md`, `docs/KNOWN-LIMITS.md` (rule 523, the fail closed line, the probe line, the self chat line, the agy folder line), `docs/modal-deploy.md`. `docs/goals.md` is untouched.

## Decisions log

- 2026-12-26: the public mark lifts the rule for every known agent. Proven system: a public repository on GitHub is readable by everyone, so sending its text to a tool adds no exposure; source https://docs.github.com/en/repositories/creating-and-managing-repositories/about-repositories (public repositories are accessible to everyone on the internet).
- 2026-12-26: the mark is read from `units.yaml` only, never inferred, as before (`umwayi/units.py:68`). A root that is not public gets no change, and the fail closed paths are kept, so a broken file never opens the rule.
- 2026-12-26: Gemini CLI is pinned to one exact version, no range, never `latest`, the same pattern as Codex and Kimi; source for the pin practice https://docs.npmjs.com/cli/v10/commands/npm-install (an exact `package@version` installs that version only).
- 2026-12-26: no API key is set anywhere; the CLI signs in later through the owner's normal sign in (the owner's decision of 2026-12-17, free options only). `tests/test_g0689d_open_source_gemini.py` pins that no `GEMINI_API_KEY` or `GOOGLE_API_KEY` appears in `modal_projects.py` code.
- 2026-12-26: not run, as ordered: no `modal` command, no image build. The version and the Node requirement come from the registry read only.

## Open questions

- The registry answer was read once through a page reader. Confirm with `npm view @google/gemini-cli version` before the image build.
- Other places say the data rule keeps free routes on public work (for example the Muse acceptance in `docs/muse-route-design.md` and `docs/projects-a-and-b.md`, section "The data rule"). Those are history of decisions of 2026-11; they still hold for a root that is not public. Owner decision: whether to rewrite them.
- `rules.yaml` is not touched. If the owner wants the reversal written as a rule, the text is: "A root with `public: true` sends the user's text to every known agent; a root without it keeps the data rule."
- The guide resolver of `docs/KNOWN-LIMITS.md` line 4197 still drops a Muse guide on a root that is not public: unchanged, consistent with the reversal.
