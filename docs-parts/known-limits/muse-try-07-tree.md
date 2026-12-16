section: Goal loop
title: What the goal tree of a module does not hold
number: 459

- Claims are names only. The tree never checks them against the files on disk: an area may name files that are not there, and `new` lists the claimed files that do not exist yet. Only the shape of each claim is checked (a relative folder or file path, no absolute path, no dot dot part, no backslash, no control character).
- Inside is text only. A file is inside a folder claim that is a prefix of it, or equal to a file claim; a folder is inside a folder claim that is a prefix of it. There is no normalization past that, and no reading of the tree.
- State moves are checked at the move. A leaf follows the table (draft to vetted, vetted to queued or draft, queued to building or back, building to done or back, done to back, back to vetted or draft). A node with children follows the parent table (draft to vetted, vetted to draft or done, done to back, back to vetted or draft): a parent is never queued or building, vetted to done is refused while a child is not done, and a done parent is never derived on its own. A child of a done parent is refused the move to back until the parent moves to back first. `ready_parents` lists vetted parents whose children are all done, deepest first, so a caller can close them in order.
- One word and one line per refusal. Every refusal carries one fixed word (shape, depth, width, outside, depends, state, size) and one fixed line that never holds a claim, a title or any other text from the file.
- Four levels, seven children, numeric order, file and count caps. A node deeper than 4 levels fails, a node with more than 7 children fails, and the nodes stay sorted by id in number order (1.2 before 1.10). A record over 400 nodes fails with the size word, and a record file over 2 MB fails on read and on write.
- No command writes the tree yet. `umwayi tree show` reads only; nothing in this step creates or changes the record file.
