# Research for G-0682b (research in the module to goal stage)

## Purpose

The owner's flow steps 2 and 7. The stage that turns a module into goals (`umwayi/goalgrow.py` and the stages it runs) had no research, and `umwayi/goalproven.py` told the panel to answer from its own knowledge. Owner rule 2026-12-25: research is mandatory, agents answer from stored research with source ids, and code refuses a memory answer. Step 7: one shared four letter word made a match, so the block held the newest six matches and not the best six. The web search ran through WebSearch because `deploy.websearch` returned nothing here (the `ddgs` library is missing).

## Current state

| Question | Choice | Sources (https) | Verdict |
| --- | --- | --- | --- |
| How is a claim checked before it is accepted? | A pass collects research for the current module first. Every prompt carries the research block. An answer with no `Sources:` line that names stored research of the same topic is asked once more, then read as no answer, with the plan check's fixed line | https://www.anthropic.com/research/multi-agent-research-system | Confirms. Workers return cited findings and a citation step attributes every claim before the result is accepted. Here the code is the citation step |
| Plan only on evidence? | The grow pass collects for the module before its first ask (`collect` hook, `deploy/growresearch.py`), as a plan does (`goalrun.ensure_research`) | https://www.anthropic.com/engineering/multi-agent-research-system | Same idea. The lead agent researches before it plans |
| How are matches ranked? | Weighted word overlap. A word of the module name (head of `MODULE: aim`) counts 3, a word shared with the item topic counts 2, with the excerpt 1. Ties keep id order | https://sourcegraph.com/blog/keeping-it-boring-and-relevant-with-bm25f.md | Same idea as a weighted field sum with a title boost. Not BM25: no length normalisation, the store is under 200 short items |
| Boost size | Head weight 3 | https://www.mintlify.com/oramasearch/orama/search/boosting | Orama advises 2 to 3 times as a start |

## Decisions log

- 2026-12-25 (G-0682b): `goalgrow.grow` takes `collect(topic, today)`. The topic is `MODULE: first 200 characters of its section` (`goalgrow.module_topic`). `treegrow.run_pass` and `growtools.run_pass_recorded` pass it through. `deploy/maingoal.py` gives both `growresearch.collector(root)`, which runs the same step as a plan (`deploy/researchstep.py`).
- 2026-12-25 (G-0682b): the one ask path of the pass (`_panel`) adds the block, checks the `Sources:` line with `research.check_reply`, asks once more on refusal (each ask counts toward the bound) and then returns no answer. Fixed pass line: `Grow: an answer of role ROLE was not accepted: no research.` and `Grow: research for module M: ...`. The `Sources:` line is cut before a stage parser reads the reply.
- 2026-12-25 (G-0682b): "Answer from your own knowledge" is gone from `goalproven.proven_prompt`. It now says to answer from the research block and end with a `Sources:` line.
- 2026-12-25 (G-0682b): `research.matching` returns worst fit first, best last. Every caller that keeps `[-6:]` (`research.block`, `orient._research`) now keeps the best six. A match still needs one shared word, so no guard changed. `orient.py` is not edited.
- 2026-12-25 (G-0682b): `research.builder_line` and `keep_builder_line` read the builder's own `Research:` line and store it as an item (who `builder line`).
- Off with `UMWAYI_RESEARCH=0`, as for plans. No new env name.

- 2026-12-25 (G-0682b, close): `goalrun._Run.keep_builder_research` stores the builder's `Research:` line (from the last lines it printed) after a build. `orient._research` uses `research.current_topic` (the current module and its section, else the head of the goal), so it ranks by the module. `goaltalk.run_talk` took its ask without research: `research=(root, topic, today)` now routes each ask through the same check (one re-ask, fixed line `not accepted: no research`). `deploy/maingoal.py` `_tree_talk` collects and passes it.
- 2026-12-26 (G-0682b, ledger row F-7, rank research relevance): done in commit 8d5efd54. The ranking is `research.score` and `research.matching` in `umwayi/research.py` (module word 3, item topic 2, excerpt 1; best fit last, ties by id). `research.block`, `orient._research` and the grow pass all keep the best six. Tests: `tests/test_g0682b_growresearch.py` `Ranking` (`test_a_real_fit_ranks_above_one_shared_word_and_the_cap_keeps_the_best`, `test_a_relevant_item_outranks_an_irrelevant_one_that_shares_a_word`). No gap found.

## Open questions

- None open for this task. A real Modal run of the grow pass and the goal talk has not been done.

Links: [panel.md](panel.md), [goals.md](goals.md).
