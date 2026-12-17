section: Users and user accounts
title: Project chat with the panel, history, the injected reply, and goal updates
number: 502

Part 4 of the users and user accounts module is pure code in `umwayi/accountchat.py`, behind the design in [the accounts design](accounts-design.md). It hangs a conversation off each part 3 project: `chat.jsonl` holds one message per line with a gapless n, a role of user, panel or system, the text, the stamp, and the goal version on a panel message that saved a new main goal. There is no board, no story, no linked tool, no report, no web app, and no page yet. Those are parts 5 to 11 of the design.

- `send` stores the user message first, then runs the injected `panel_reply` with a context of project name, part 3 outline, current main goal text, and the last 10 messages. A raising panel or a bad shape stores one system line: `The panel could not answer. Nothing was changed.` The user message stays.
- A reply goal that differs from the current one saves through part 3 `save_goal` and the new version number stays on the panel message. An identical goal saves nothing. An oversize goal stores the panel message without a version plus a system message with the fixed refusal line, and the goal is unchanged.
- Every other refusal uses the part 1 fixed line with no detail: `The account request was refused.` It covers a bad pid, another user's project, a path trick, a corrupt file, an empty, blank or control character text, a message over 8 KiB, and the rate limit.
- The full chat keeps its own line: `This chat is full for now.` At most 2000 messages live per project. A secret shaped message keeps its own line and is never stored: `That looks like a secret. It was not saved. Keep secrets in the host's settings.` Shapes only; no real value is ever in a test.
- The rate limit counts 30 user messages per rolling 60 seconds per user across projects, by the passed `now`, with stamps in `<root>/accounts/<uid>/chat-rate.json`. A corrupt rate file fails closed.
- Each message appends as one full line with one write plus fsync under the part 1 file lock, like the part 3 versions file. Readers recheck the gapless numbering, so a half line fails closed.
- An admin read of another user's chat is audited with what `get_project` and visible to that user. Writes stay owner only. `history` takes no clock, so the audit stamp for an admin poll read is None.
