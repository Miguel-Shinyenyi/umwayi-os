date: 2026-12-08
pr: none
what: The guide's check prompt states that the reason is one line of 5 to 300 characters, as the tester's prompt already did for evidence. An answer of the tester or the guide that cannot be read now leaves the parser's fixed word in the logbook (`Unparsed answer of the check: shape.`), never the answer. G-0013 and G-0014 ended as needs owner, cause result_unparsed, and nobody could tell why; a reason over 300 characters gives exactly that. Code: owner stop.
tests: `tests/goal/test_check_answer_limits.py` (the prompt states the limit, one fact per parser word, a 400 character reason ends unparsed with shape in the logbook and no answer text).
