# Run log

- planner: skipped (PLAN.md already written by user)
- coder: implemented T1-T10 (CLI add/list/show/delete/scale/shop), verified by hand
- tester: STATUS: PASS (208 passed, 0 failed)
- frontend: added web.py + static page, `recipebox web` on 127.0.0.1:8770
- tester (web): STATUS: PASS (303 passed, 0 failed); note: Windows port reuse may let two servers bind same port
- reviewer (round 1): CHANGES REQUESTED - MUST FIX: web.py port reuse on Windows; models.py from_dict accepts servings<1 / bad quantities
- frontend (fix): web.py uses _Server with no SO_REUSEADDR on Windows + SO_EXCLUSIVEADDRUSE; busy port now exits 1
- coder (fix): models.py from_dict rejects servings<1 and non-finite/<=0 quantities
- tester (after fixes): STATUS: PASS (362 passed); 1 of 3 runs had 2 flaky 403 tests (WinError 10053: web.py replies before reading body)
- frontend (fix): do_POST drains body before early 4xx; w11 tests 5/5 stable, full suite 362 passed
- reviewer (round 2): VERDICT: APPROVED (0 MUST FIX; nice-to-haves listed in review.md)
- docs-writer: README.md, CHANGELOG.md, .gitignore written
