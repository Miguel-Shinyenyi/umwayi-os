date: 2026-12-18
pr: none
what: the self project is enabled, so a deploy schedules a slice of it every six hours
tests: python3 -m unittest tests.test_modal_projects tests.test_deploy_projects tests.test_g0304_deploy

The owner enabled the self project on 2026-12-18. Until now a deploy of the Modal app scheduled nothing, because every project in `deploy/projects.json` was off. With this change the self project has `enabled` set to true, so each deploy schedules one slice of it every six hours. A slice first checks which helper CLIs are signed in for the project's owner. With none signed in it starts nothing and says so, so the change does no work until the owner has signed in the helpers and put their user id in the `owner` key.

Picture a bus line that was built but kept out of service. This change puts it on the timetable. The bus leaves on time. If nobody holds a ticket yet, the driver reads out that nobody can board and drives nowhere. The two tests that said no project is enabled now say exactly one is, the self project, and the docs and the Modal file header say the same.
