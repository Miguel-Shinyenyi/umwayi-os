date: 2026-12-12
pr: 370
what: `umwayi queue answer` with no terminal. It was refused for every caller that is not the owner's terminal, so the outside builder could not answer a row the owner asked it to answer. Now the rules gate is asked with the action type `queue_answer` (the row id, never the answer): only the owner's own Yes rule lets it through, with the kill switch off and the entry written; autonomy is never allowed on it. The refusal names the action type. The panel's rule check also stops on the kill switch now.
tests: `tests/test_owner_stop.py` (`QueueAnswerTerminalTests`): a pipe with and without the rule, the kill switch, a broken rules file, a real pseudo-terminal.
