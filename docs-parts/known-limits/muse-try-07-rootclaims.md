section: Grow pass fixes
title: What the root leaf slice and the created file check still do not cover
number: 495

The root leaf slice (Q-0684, 2026-12-17) widens the vote slice when a leaf names file paths outside its claimed areas. Every path token in aim and checks that exists in the code map adds its area, and when a leaf claims the root only because of a new root file, folders named in checks add their area too. At most 6 extra areas, never an owner file, never a protected area, never the root itself, sorted and capped, under the same slice limit. When the leaf names nothing else, the slice is byte for byte todays. A leaf that creates check.sh at the root now shows the go, js, src and py areas beside the root README, so the judge sees the tests the aim names.

The created file check (Q-0684, 2026-12-17) counts a check as runnable when its command names a file the leaf creates. When the leaf has a new list, a later word that is file-like and not in the map still passes when it equals a path in new, a basename of new, or a word in the aim. Only the exact path or its basename. A file-like word not in new, aim or map is refused. A leaf without new keeps todays vet. The prose rule stays: test that the cart works is refused with reads as a sentence.

- The slice adds areas only from path tokens with a slash that exist in the map. A language name alone (Go, JS, TS, Python) adds nothing; the leaf must name a path like py/test_cart.py.
- The root second step adds a folder from checks only when the exact file is not mapped yet but its folder is a mapped area. A bare file name with no slash adds nothing there.
- The vet excuse needs new. A leaf with an empty new list keeps todays result even when its aim names a file; the aim excuse applies only beside new.
- The missing file refusal needs new too. Sh missing.sh passes on a leaf without new and is refused on a leaf with new that does not name it.
- File-like means a slash (relative only) or a basename with a lettered stem and a short alphanumeric extension. Flags, absolute paths, ./... and module dots like py.test_cart are not file-like and never refuse.
- The prose check runs first. A line that reads as prose stays refused even when it names a created file.
