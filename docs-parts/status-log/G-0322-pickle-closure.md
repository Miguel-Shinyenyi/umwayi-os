date: 2026-12-18
pr: none
what: the project function no longer names a function of its own module, so the container can load it
tests: python3 -m unittest tests.test_g0322_pickle tests.test_modal_projects tests.test_g0304_deploy

After the Python path fix, the first slice run by hand on 2026-12-18 got one step further and failed on the next name: "No module named modal_projects". The project function is pickled by value with its closure. It called two helper functions of the same file, and a function of a module is pickled by reference, as `modal_projects._slice`. The container has no module of that name, so the load failed. This change moves the body of both helpers into the project function, so the function names only plain values, the package `modal` and the importable package `deploy`. It also finds the Volume by name in the container, because a Volume object captured in the closure would have to be hydrated when the function is pickled.

Picture a recipe card that says "see the sauce on page 4 of the cookbook", sent to a kitchen that was never given the cookbook. The fix writes the sauce on the card.

I checked it with the real Modal serializer on this machine: the old file pickled the name `modal_projects`, and the new pickle loads in a clean interpreter that has only the repo folder on its path, as the container has. The tests read the body of the function and fail on the old file and pass on the new one. The real proof is one slice on Modal.
