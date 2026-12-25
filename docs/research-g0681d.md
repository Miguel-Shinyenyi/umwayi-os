# Research G-0681d: judges that stay reliable

## Purpose

The Modal run e2e33 lost three judge asks to the run lock, counted a silent judge as a reject four times, drew the same silent judge again and again, and mislabelled a slow start as a usage limit. This file keeps the proven ideas the fixes copy. Searches were made on 2026-12-25 with the WebSearch tool (`python3 -m deploy.websearch` returned nothing: ddgs is missing).

## Current state

- Circuit breaker and cool down: Envoy outlier detection ejects a host after 5 consecutive failures, for a base time of 30 s multiplied by the number of ejections, capped at 300 s, with jitter against a thundering herd. Source: https://www.envoyproxy.io/docs/envoy/latest/api-v3/config/cluster/v3/outlier_detection.proto
- Active health check: a passing check returns an ejected host and clears its counters. Same source.
- Quorum with abstentions: under Robert's Rules an abstention is a non vote. It does not count toward a majority of votes cast, and a present member who abstains still counts toward the quorum. Sources: https://robertsrules.com/frequently-asked-questions/ and https://doj.state.or.us/oregon-department-of-justice/public-records/attorney-generals-public-records-and-meetings-manual/appendix-k
- LLM as a judge: the same judge gives unstable verdicts on the same input, even at temperature 0. Sources: https://arxiv.org/html/2510.27106 and https://arxiv.org/html/2412.12509v2

## Decisions log

- A judge with no usable answer is an abstention (the Robert's Rules non vote), never a reject. The reserve sits in; the quorum of two real verdicts stays. No guard is loosened.
- A judge with no usable answer in three votes in a row is out for one hour (Envoy: consecutive failures, then a timed ejection). A real verdict clears the count (a passing check clears the counters). The hour is fixed here; a growing time is open.
- A lock refusal is started again up to three times with a growing, jittered wait (5 to 10 s, then 10 to 20 s), as a client backs off. The refusal names the exclusive holder (`lslocks` idea: the holder writes its pid and command into the lock file).
- A judge beside a build takes the lock of its own folder shared (`UMWAYI_WORK_READER=1`), so two judges of one folder never refuse each other.
- Verdict flips on a recheck are not removed: a recheck note is a new input by design (`deploy/judgecache.py`), and the latest verdict counts and is said. LLM judges are not repeatable; cutting the asks is the only lever, and the cache already does it for an accepted plan.
- The results table says `slow_start` from the run's exit class, read before the limit mark file (a slow start writes the same hour mark as a limit).
- "Main goal withheld" is the data rule (`datarule.reads_user_text`): a helper that may not read the owner's words does not get the main goal. It is kept and not loosened. A reject of a withheld judge on `scope` or `not_the_goal` is already discounted (`_discount_uninformed`).

## Open questions

- Should the hour of a silent judge grow with each bench, as Envoy multiplies the ejection time?
- Should the judge context line list the research block? It is added in `deploy/panelstep.py` per topic, so the line cannot name it from `shadow.context_facts` alone.
- `slow_start` is not yet one of `agentresults.CAUSES`, so the table still reads it as `unclear` until that tuple names it.
