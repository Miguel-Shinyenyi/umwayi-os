section: Goal supervisor
title: The usage limit pause is not proven against a real limit
number: 402

- The usage limit lines are fixed patterns taken from what Claude Code has printed. No helper was run to its real limit, so the patterns, the exit code and the reset time are not proven. A helper that says it another way fails the run as before.
- The supervisor stays alive and holds the run lock for the whole wait, so no other task of that root runs meanwhile. A supervisor that is killed during the wait leaves a lost task, as any killed supervisor does.
- A helper that prints one of the lines for another reason and exits with a code that is not 0 is paused too, up to 8 times.
- A planning run that pauses adds the paused run's spend to what it records as spent.
- OpenCode and Kiro helpers: their limit lines are not known and not matched.
