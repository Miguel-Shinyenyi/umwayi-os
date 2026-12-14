section: Goals
title: What the check for a build that made nothing does not cover
number: 430

- It ends a build only when no file of the packet changed and a listed file is not there. A build that changes one listed file with one empty line is work to it, and goes to the tester as before.
- A task whose listed files are all there and unchanged is not judged: its work may already be on main. The tester decides, as before.
- The next try has the rights of a first build, so it may also change a test file the packet lists that was already there. That is what a first build may do; the fix scope would have refused it.
- A task ends this way at most as often as the fix cap allows: three tries that make nothing still go to the owner.
- The plan is not checked. A packet that lists the wrong files (G-0193 T-02 listed files that do not hold what its checks name) still fails later, at the tester.
- Why the builder made nothing is not looked at. A helper that ran with its workspace untrusted made nothing; this change only stops paying for what follows.
- None of this ran with a real helper.
