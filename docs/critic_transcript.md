# Generator–critic transcript: Task 3, ingredient scaling

Student: Tassnim ghellab — ID 2309115423

Task: `GET /recipes/{id}/scaled?factor=2` returns the recipe with ingredient quantities
multiplied by `factor` (for example "200 g flour" becomes "400 g flour").

## How this record was made

The generator and critic ran as separate agents in this session. The table below uses
the git history of `starter/` as the source for each round: the commit subject, the
commit body, the files changed, and the pytest total reported after that round.

The critic's full review text for each round was **not** saved verbatim in this
folder. The findings below are the ones named in each revision commit. Read the
commit diffs for the exact code changes.

## Rounds

| Round | Commit | Result | Tests passing | What the critic required |
|---|---|---|---|---|
| 0 (draft) | `00d2629` | REVISE | 26 | Generator's first version: `GET /recipes/{id}/scaled` with a `factor` query parameter. |
| 1 | `b27a3d5` | REVISE | 48 | Handle mixed numbers ("1 1/2 cups"), guard against overflow, support unicode fractions, and update the docs. |
| 2 | `66f8007` | REVISE | 65 | Handle tab and newline in mixed numbers, narrow the error handling (stop catching broad exceptions), and check that the factor is finite. |
| 3 | `5cd8d7d` | REVISE | 77 | Guard against a missing space before a unit suffix, fix decimal tie rounding, add a digit precheck, and use a temporary database in tests. |
| 4 | `be8d197` | SIGN-OFF | 100 | Fix an ID overflow that returned 500, normalize a factor of 1, and isolate the test database with `conftest.py`. |

Final result: the critic signed off in review 5, after 4 REVISE rounds. The final suite
is 100 passing tests (`pytest`, run from `starter/`).

## Notes on the critic's role

- The critic checked the code against this rubric: correctness, tests (success and
  failure cases), and clarity.
- Each REVISE round produced a commit with real code changes. No round was skipped.
- The critic's findings were accepted when the generator's change matched them. Some
  findings were not in the rubric, and the commit messages show where the scope grew.

## Open items

All items from the sign-off review are now handled:
- Repeated ids in `/shopping-list` are de-duplicated and tested.
- Empty tokens (for example `1,,`) return 422 and are tested.
- Non-ASCII digits (for example Arabic-Indic one) return 422 and are tested.
- Digit-limit boundaries are tested: exactly the limit scales at factor 1, and doubling it returns 422.
- "2 3 eggs" scales only the first number (`4 3 eggs`). This is intended and covered by `test_bare_integer_then_integer_scales_first_only`.

Remaining limits: scaling is text-based and handles the formats listed in `scale_ingredient`. Other formats are returned unchanged.
