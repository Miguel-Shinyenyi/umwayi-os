date: 2026-12-18
pr: 495
what: G-0312 image fixes found by the first Modal image build
tests: python3 -m unittest tests.test_g0304_deploy tests.test_g0304_logins tests.test_modal_projects

The first image build on Modal failed at the Antigravity step. The line looked for a file named `agy` in the archive, but the program inside is called `antigravity`, which is also what the Homebrew package on the owner's Mac shows. This change finds the program by either name, makes it executable and writes an `agy` wrapper that turns off its auto update, so the pinned version stays put. The OpenCode step had the same kind of guess, a file at the top of its archive, so it now unpacks to a folder and finds `opencode` by name.

Picture a delivery driver told to collect a parcel labelled with one name, when the box in the warehouse carries another. The driver goes home empty handed. Now the driver is given the warehouse list: look for either label, take the first box that matches, and put the right label on it.

Nothing here changes what runs after the image is built. Each further failure of the first deploy is added to this change.

The same change adds the clean setup steps for the Modal client to `docs/modal-deploy.md` and a script, `docs/umwayi-modal-setup.sh`, that makes the Python 3.12 environment, installs exactly `modal==1.7.1` and refuses any other word on its command line. On 2026-12-18 a stray `cd` pasted onto the `pip install` line made pip install an unrelated package of that name and run its build code, so the script closes that door.

The owner also enabled the `self` project in `deploy/projects.json` on 2026-12-18, so a deploy now schedules a slice of it every six hours. A slice that finds no signed in helper starts nothing and says so. The two tests that said no project is enabled now expect exactly the `self` project.
