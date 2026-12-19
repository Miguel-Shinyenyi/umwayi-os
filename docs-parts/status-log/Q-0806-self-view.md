date: 2026-12-17
pr: none
what: Q-0806, the admin sees umwayi-os itself as a live, interactive self building project with private items
tests: python3 -m unittest tests.test_q0806_self_view

Before this change, the accounts app showed a user only the projects that user made. umwayi-os, the project that builds itself, was invisible there, so the person who runs it had to read files and logs to know what it was doing.

Picture a ship's captain who used to learn how the ship was doing only by walking below deck and reading the engineers' notebooks. Now there is a bridge window: the captain sees the engine gauges, the list of jobs and the crew's messages as they change, and can drop a new job into the crew's inbox or ask the first mate a question. The captain still cannot steer from the window. Steering, stopping and docking stay at the helm, in the command line.

The page is for the admin only. It shows the board, the goal tree, the queue with its private notes, the driver, the day's calls and the open pull requests, and it refreshes about every 5 seconds. Inside the running build a small thread writes a fresh state file every 10 seconds for the web app to read. The admin can add a queue task and talk with the panel. The page has no route to approve, merge, stop or run anything.
