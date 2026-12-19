date: 2026-12-19
pr: 519
what: A goal is claimed on the remote before it starts, so the Mac and Modal never run the same goal
tests: tests.test_g0352_goal_claim, tests.test_deploy_container, tests.test_goalpush, tests.test_modal_projects, tests.test_g0304_deploy

The Mac and Modal push to one repo, and nothing stopped both from running the same goal. The owner asked for the repo to be the referee. With UMWAYI_CLAIM set, a side now pushes one branch named for the goal before it starts it, and a push to a branch that exists is refused, so the check and the claim are one step. The loser says who holds the goal and does not start it. A claim older than six hours with no newer task commit can be taken over, and the branch is deleted when the goal is done or stopped. A failed GitHub call stops the goal. The encrypted note the owner asked as an option is only checked, not built. Not run on Modal yet. A goal made on Modal now carries the side letter too (G-M0001), so a Mac goal and a Modal goal can never share a claim name.
