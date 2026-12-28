date: 2026-12-28
pr: 591
what: The panel's fix try after a reject reads the failed CI of the same head and tells the builder the failing tests with the judges' words, as the one CI fix of that head (Q-1783, E47-02).
tests: tests.test_g0720c_panel_ci_packet (7, fail first on HEAD copy); panelstep, g0568, goal_ci, g0639, g0325, g0544, g0558, g0567, g0719a, q0272 ran green.
