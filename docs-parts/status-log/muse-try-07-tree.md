date: 2026-12-15
pr: none
what: Muse Code try 7, step 3: the tree of goals of the current module, read and checked by code with no helper
tests: python3 -m unittest tests.test_muse_try_07_tree

A goal that grows keeps its shape in one record file: each node has a dotted id, a title, an aim, an area of claims, the claimed files that are new, checks, depends, a parent and a state. Every rule has one fixed refusal word, and every state move follows one table, so a wrong tree fails the same way each time it is read or written.

It is like a seating plan where each card names its table and its seats, and the usher only seats cards whose tables sit inside their parent table, in number order, down four rows of at most seven chairs each. A card that points at a table that is not there, or that sits in the wrong row, goes back with one word.
