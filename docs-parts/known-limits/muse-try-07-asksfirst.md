section: Shadow mode, try 7
title: What the asks first gate of the slice does not cover
number: 490

The asks first gate (2026-12-16) prints the ask mark only when the map record has a rules file and names a builder; otherwise a file marked ask prints with no mark, the folded and head lines drop the asks first count, and the owner only count stays only when above zero. With both flags set every byte stays as before. No extra sentence was added to the header: a header with no counts still reads as one line. The excerpts step is untouched.

- The gate reads the record flags only. A stale or wrong map still gives a wrong slice with no warning from this step, as the slice step already records.
- The drop order still prefers owner only files last. A hidden ask file is still dropped before an owner only file when the slice is cut.
- The live tree of this repository names no builder, so its live slice now hides the ask marks. The both flags path is pinned by a test that sets a builder on the real map.
- A root with no rules file gives every file yes in the map, so its slice holds no mark either way; the gate matters for roots with a rules file and no builder, where the bare ask marks misled the guide.
