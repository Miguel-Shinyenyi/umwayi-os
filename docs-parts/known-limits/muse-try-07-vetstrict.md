section: Grow pass fixes
title: What the stricter vet rule still does not cover
number: 491

The stricter vet rule (2026-12-16) counts a check as runnable only when its first word is a program on PATH or a file of the map, the line splits with shlex, and it does not read as prose. It reads as prose when every later word is plain (letters and apostrophes only) and there are at least 2 later words. A line that equals or starts with the project test command or a tools entry still passes, as does a language runner with a second word outside a small stop list. A leaf with only prose checks is refused with the count; when a prose check starts with a program name the detail adds reads as a sentence.

The backtick split (2026-12-16) runs before the vet in the gaps and proven parsers. When a check line starts with a backtick span, the text inside is stored as the command and the rest as a sentence, both without backticks. The stricter prose rule then applies to the command, so a backticked prose span stays refused.

- The vet never runs a check. A command that fails from the project root still passes, and a first word on PATH passes even when the rest of the line names files that do not exist.
- One plain word after the program still passes. Echo hello and make test read as commands; echo it works and make sure the page loads read as sentences. A two word sentence with a runner and a plain second word outside the stop list also passes.
- The stop list is small and fixed. That, the, a, an, it, sure, all, each, every, this, if, whether and to mark prose after a runner; any other second word marks a command. A sentence that starts with a runner and a word outside the list still passes.
- The test command and tools come from the caller. The tree vet command reads the default command only; a project with its own command needs the caller to pass it, or a prose-like custom command is refused.
- Quotes inside words are read as quoting. A word that starts or ends with a single quote never counts as plain, so a quoted argument always reads as a command part. An apostrophe inside a word still counts as plain, but the line then fails the shlex split and is refused anyway.
- Only a leading span splits. A line with no leading backtick is unchanged. An unmatched backtick, an empty span, a span with a newline, or more than 300 characters stays as is and is refused.
- The gaps answer joins checks with a semicolon, so a backticked command holding a semicolon still splits at that mark. The grep example passes through proven and the vet only.
- A check longer than 300 characters cannot land in the tree, so a 400 character span is refused by the length cap in gaps and by empty checks in proven, not by the vet alone.

The owner said yes to the stricter rule on 2026-12-16: 'yes build the stricter vet rule as a separate Muse task'.
