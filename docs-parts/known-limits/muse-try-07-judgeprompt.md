section: Grow pass fixes
title: What the judge future aim note and the created files block still do not cover
number: 500

The judge future note (Out-17, 2026-12-17) tells both judges that the aim describes a change not made yet. Judge the aim against what the slice shows today, not whether the change already exists. A file, test or helper that the aim or the new list names is created by the goal and need not be in the slice. Reject for a missing test only when the aim asks for no test, or names a test file the slice shows already exists and contradicts. Never give tests_missing and wrong_behaviour for something the goal itself adds or fixes. The node new list is carried as the files the goal creates block when it is not empty. Without new files the prompt is the old text plus the fixed lines only. The verdict line and the nonce handling are unchanged.

- The note covers only the vote prompt. The there, gaps and proven prompts are unchanged.
- The block lists only the node new list. A path named only in the aim text and not in new is excused by the aim words alone, with no block line.
- A missing test refusal still needs judge care. When the aim asks for a test and names no file, the judge decides from the slice alone.
- A contradiction still rejects. Ask17, where the aim contradicts what the slice file says it does, stays a reason to reject.
- Number 499 is held for the parallel g301 build on another branch, so this branch alone shows a gap at 499 until both merge.
