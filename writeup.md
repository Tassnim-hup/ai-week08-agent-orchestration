# Week 8 Writeup: Agent Orchestration (Recipe Box Sprint)

Student: Tassnim ghellab — ID 2309115423

## Summary

- **Part I**: two independent tasks were built by two agents running at the same time,
  each in its own git worktree. Both were merged into `main` with no conflicts.
- **Part II**: one task (ingredient scaling) went through a generator–critic loop with
  4 revision rounds before the critic signed off.
- **Result**: `pytest` passes 100 tests on `main`, starting from 3 in the baseline.

## Part I: concurrent agents in git worktrees

| Task | Branch | Commit | What it does |
|---|---|---|---|
| 1. Shopping list | `task-a` | `c5eede0` | `GET /shopping-list?ids=...` merges ingredients from several recipes into one de-duplicated list. |
| 2. Tag filter | `task-b` | `47245b1` | `GET /recipes?tag=...` returns only recipes with that tag. |

**Worktree setup.** I first tried to have the agent tool create each worktree
automatically (`isolation: worktree`). That failed with "not in a git repository",
so I created the worktrees by hand:

```bash
git worktree add ../recipe-task-a -b task-a
git worktree add ../recipe-task-b -b task-b
```

The worktrees are still in place at `week08-orchestration/recipe-task-a` and
`week08-orchestration/recipe-task-b`.

**Collisions and risks.** Both tasks edited `main.py`. The edits were in separate
regions of the file, so git merged them cleanly (merge commit `c9700df`). The risk
remains: if the two tasks had touched the same function, the merge would have
conflicted, and each agent would have had to resolve it. After merging, the full suite
passed.

## Part II: generator–critic loop

Task 3 (ingredient scaling) was run as a loop. The generator wrote a draft and the
critic reviewed it against a rubric of correctness, tests (success and failure cases),
and clarity. The generator then revised. The critic signed off after 4 REVISE rounds.

The round-by-round record, with commit hashes and test counts, is in
`starter/docs/critic_transcript.md`. Those round counts come from the git history and
test runs. The critic's full review text was not saved verbatim, so the transcript
records the issues named in each revision commit.

| Round | Result | Tests passing |
|---|---|---|
| 0 (draft) | REVISE | 26 |
| 1 | REVISE | 48 |
| 2 | REVISE | 65 |
| 3 | REVISE | 77 |
| 4 | SIGN-OFF | 100 |

## Autonomy and supervision

- **Part I agents** worked in their own worktrees and committed to their own branches.
  The merge into `main` was done in this session.
- **Part II generator** wrote the code and tests, then revised after each critique.
- **Part II critic** reviewed the code against the rubric and returned ACCEPT or REVISE.
- **Supervision**: the final state was checked with the full test run (100 passing)
  and the git history. I did not record permission settings for each agent, so this
  section does not claim any specific limits on them.

Note on roles: the generator and critic were separate agents, but both ran inside one
session with the same underlying model. The critic is not an independent reviewer in
the way a second human would be.

## What I learned

Running two agents at once is only safe when their work is separated by design. Here,
the tasks touched different parts of `main.py`, so the merge was easy. In a real
project I would split the work by file or module first. The generator–critic loop was
useful because each REVISE round caught a real edge case, such as an ID overflow that
returned a 500 error and a factor of 1 that was not normalized. Loops like this only
work with a rubric the critic can check against, and with tests that the critic can
run. Without those, the critic is just a second opinion.

## Open items

All items from the sign-off review are now handled:
- Repeated ids in `/shopping-list` are de-duplicated and tested.
- Empty tokens (for example `1,,`) return 422 and are tested.
- Non-ASCII digits (for example Arabic-Indic one) return 422 and are tested.
- Digit-limit boundaries are tested: exactly the limit scales at factor 1, and doubling it returns 422.
- "2 3 eggs" scales only the first number (`4 3 eggs`). This is intended and covered by `test_bare_integer_then_integer_scales_first_only`.

Remaining limits: scaling is text-based and handles the formats listed in `scale_ingredient`. Other formats are returned unchanged.
