date: 2026-12-18
pr: none
what: the Modal image has the repo folder on its Python path, so a serialized project function can load
tests: python3 -m unittest tests.test_g0319_pythonpath tests.test_modal_projects tests.test_g0304_deploy

The first slice run by hand on 2026-12-18 failed before any code ran. The project function is sent to Modal as a pickled object. That object names a helper function of the same file by its module path, `deploy.modal_projects`, and so the container must be able to import the package `deploy` at the moment it loads the function. The repo was copied to `/opt/umwayi-os`, but that folder was not on the Python path. The path was only added inside the function body, which runs after the load, so the load failed with "No module named deploy". The scheduled slices every six hours would have failed the same way.

Picture a new hire handed a task card that says "see the manual on shelf B", on a day when nobody has told them where shelf B is. They are told where the shelf is only after they start the task, so they never start it. The fix tells them on day one.

This change sets `PYTHONPATH` to the repo folder as a layer of the image, before the files are added, because Modal needs the added files to be the last layer. Tests pin the layer, its place and that no layer follows the files.
