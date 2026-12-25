# Research behind G-0682c (the web chat goes through research, a vote and the user's agree)

## Purpose

Show which proven ideas the new chat path copies. Rule: the panel does not save a goal on its own word. Research comes first, three members vote, and the user's own `agree` is the only thing that saves it.

## Current state

| Part | Proven idea copied | Source |
| --- | --- | --- |
| The chat answers from stored research and a `Sources:` line is checked by code (`deploy/chatwire.py`, `research.ask_checked`). The research topic is fixed, so no user text reaches a search service. | An elicitation chatbot asks, records and checks gaps before it writes a specification. Requirements the agent inferred stay unconfirmed until the user confirms them. | https://arxiv.org/pdf/2608.28979 (AREAs-Lab), https://www.alphaxiv.org/abs/2507.02564 (LLMREI) |
| A proposed goal is held in `.umwayi/chat-proposal.json` with its hash, verdict and views. It expires after one day and is dropped when written. | Human in the loop: pause before the write, store the pending action, run it only on an explicit approval. Show the reviewer the exact change. An approval must not be reusable for ever. | https://www.scalekit.com/blog/human-in-the-loop-tool-calling, https://www.agentpatternscatalog.org/patterns/human-in-the-loop/ |
| `main-goal.md` is written only on `agree`, through `atomic_write`, after a backup of an existing file (`umwayi/panelbackup.py`). | The check sits in the code that performs the write, and the target is protected against a write with no approval. | https://dev.to/datamarcos/human-in-the-loop-ai-agents-how-to-add-approval-steps-before-sensitive-actions-2h8b |
| A project with code is absorbed with one fixed line (`deploy/absorb.py`), and its draft goes to the same vote. | Same path for a new and an existing project: read first, then propose, then confirm. | https://arxiv.org/pdf/2611.23260 (a requirements agent asks, writes a draft, the user inspects and refines) |

`python3 -m deploy.websearch` returned nothing here (the `ddgs` library is not installed), so the sources came from WebSearch. The pages were not opened in full; only the search summaries were read.

## Decisions log

- 2026-12-25: the chat reuses `maingoal.view_prompt`, `parse_view`, `agreed` and `with_verdict`. Nothing is copied. `main-goal.md` has one writer shape.
- 2026-12-25: the research topic is a fixed text, not the user's words. Privacy rule: the user's text goes only to the project's own helpers that the data rule allows.
- 2026-12-25: a chat with fewer than three allowed helpers answers but proposes no goal.
- 2026-12-25: the chat does not call the warm up turn of the helpers after `agree`. The driver reads `main-goal.md` when the queue runs low.
- 2026-12-25 (owner, via the coordinator): no helper warm up inside the web request. `agree` writes the file and the driver reads it when the queue runs low.
- 2026-12-25: `accounts-ui/project.html` has a hidden Agree button. `app.js` shows it only while the panel's last message holds the verdict line, and a click sends the word `agree` through the same chat send.
- 2026-12-25: three older tests that drive `panel_reply_from_env` set `UMWAYI_RESEARCH=0`, so they stay about the data rule and the wiring. Research has its own tests.

## Open questions

- None open.
