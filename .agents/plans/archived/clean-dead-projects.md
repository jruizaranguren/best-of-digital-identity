# Monthly removal of dead projects

| Field | Value |
| --- | --- |
| Issue | [#215 Clean dead projects](https://github.com/jruizaranguren/best-of-digital-identity/issues/215) |
| Opened | 2026-12-11 |
| Closed | 2026-12-11, done |

## Goal

A GitHub Actions workflow runs once a month. It finds the projects in `projects.yaml` that the
list marks as dead (💀) and, only when there is at least one, opens a pull request that removes
them. A maintainer reviews and merges the pull request. Nothing is removed without that review.

## Dead, as this repository defines it

The rule is best-of-generator's 💀 status, copied exactly
(`src/best_of/generators/markdown_list.py` and `default_config.py`):

- `months = (today.year - date.year) * 12 + today.month - date.month`, with `date` the project's
  `last_commit_pushed_at`, or `updated_at` when that is empty.
- The project is dead when `months > project_dead_months`. The generator defaults
  `project_dead_months` to 12. The script reads it from the `configuration` section of
  `projects.yaml` when it is set there, so the two never disagree.
- A `resource` entry (the `groups` category) has no activity data and is never dead.

## Decisions

Decided with the user on 2026-12-11:

1. **Data source: the latest `history/<date>_projects.csv`.** The weekly `update-best-of-list`
   workflow writes it with the generator's own collected metadata, so the check needs no token and
   no API calls and sees the dates the README shows. The run fails if the newest snapshot is older
   than 14 days, because that means the weekly update pull requests are not being merged.
2. **Exceptions: a keep-list, `config/keep-dead.yaml`.** It lists projects that stay on the list
   while dead, each with a reason. The check skips them.
3. **One pull request, refreshed.** It comes from the fixed branch `cleanup/dead-projects`, removes
   every dead project and lists them. A later run updates that pull request if it is still open
   instead of opening another one.

## Current state

The snapshot of 2026-12-11 gives 32 dead projects out of 183 entries. They range from `crypto` and
`openbr` at 13–14 idle months to `facenet` at 104, and include widely used projects (`passport`
with 23K stars, `face-api-js`, `deepfacelab`, `deepfacelive`) and finished specifications
(`sidetree`, `presentation-exchange`, `universal-wallet-interop-spec`).

Six non-resource entries have no activity date in the snapshot, so the check can't judge them:

- `vc-api` (`w3c-ccg/vs-api`), `decentralized-web-node` (`decentralized-identity/decentralize-web-node`)
  and `didcomm-messaging` (`decentralized-identity/didcomm-messagging`), whose `github_id`s look
  misspelled.
- `procivis-one-core`, `go-webauthn` and `oauth2-proxy`, whose collection failed.

These are reported, never removed. Fixing their ids is a separate change.

## Steps

### 1. Keep-list `config/keep-dead.yaml`

```yaml
# Dead (💀) projects that stay on the list. scripts/dead_projects.py never proposes them.
- name: passport
  reason: Still the reference Node.js authentication middleware, finished rather than abandoned.
```

- `name` must match a project `name` in `projects.yaml`. `reason` is required.
- Done on 2026-12-11: the user chose the first keep-list, and the file holds `passport`,
  `face-api-js`, `facenet`, `deepfacelive`, `deepfacelab`, `sidetree` and
  `presentation-exchange`. `ja3` was replaced by its successor `ja4` (`FoxIO-LLC/ja4`). That leaves
  24 projects for the first removal pull request. The user decides on that pull request about
  `crypto`, `indy-node` and `openbr`, which are borderline because of 2026 pushes outside the
  default branch.

### 2. Script `scripts/dead_projects.py`

Python 3.9+, standard library plus PyYAML, like `scripts/projects_check.py`.

- **Inputs:** `projects.yaml`, `config/keep-dead.yaml`, and the newest `history/*_projects.csv`
  by the date in its file name.
- **Options:**
  - `--today YYYY-MM-DD` defaults to the current UTC date, so tests can be reproduced.
  - `--max-age-days` defaults to 14 and sets how old the snapshot may be.
  - `--apply` removes the dead entries from `projects.yaml`.
  - `--report PATH` writes the pull request body as Markdown.
- **Checks that fail the run:**
  - The snapshot is too old.
  - A keep-list name is not in `projects.yaml`.
  - A keep-list entry has no `reason`.
- **Warnings, reported but not removed:** entries without an activity date, and `projects.yaml`
  projects missing from the snapshot because they were added after the last weekly update.
- **Removal keeps the file's formatting.** It works on lines and does not dump the yaml again, so
  comments, key order and quoting stay as they are. An entry is the block from its
  `  - name: <name>` line up to the next line that starts with `  - ` or the end of the file. The
  script fails if a name matches zero blocks or more than one. After removing, it parses the
  result with PyYAML and checks that exactly the expected names are gone.
- **Exit status:** 0 with no dead projects, 0 with dead projects found, and 1 on a check error.
  The workflow learns whether there are dead projects from a `dead_count=<n>` line written to
  `$GITHUB_OUTPUT` when that variable is set.
- **Report:**
  - A table with the name, category, repository link, last activity date, idle months and stars,
    sorted by idle months.
  - A "Could not be checked" section listing the entries without dates.
  - The snapshot file used.
  - How to keep a project: restore its entry in this pull request and add it to
    `config/keep-dead.yaml` with a reason.
  - A footer saying the next run rebuilds the branch from `main`.

### 3. Justfile recipe

```just
# List dead (💀) projects from the latest history snapshot; pass --apply to remove them
dead-projects *args:
    python3 scripts/dead_projects.py {{args}}
```

### 4. Workflow `.github/workflows/clean-dead-projects.yml`

- **Triggers:** `schedule: cron "0 8 2 * *"`, on the 2nd of each month at 08:00 UTC, after the
  first weekly update of the month has usually been merged. Also `workflow_dispatch`, with a
  `dry_run` boolean input that only writes the report to the job summary.
- **Permissions:** `contents: write` and `pull-requests: write`. The repository already lets the
  workflow `GITHUB_TOKEN` write and create pull requests, which was checked on 2026-12-11.
- **Steps:**
  1. `actions/checkout@v7` on `main`, with `fetch-depth: 0`.
  2. `python3 -m pip install pyyaml`.
  3. Run the script directly, since `just` isn't installed on the runner:
     `python3 scripts/dead_projects.py --apply --report "$RUNNER_TEMP/body.md"`. Append the report
     to `$GITHUB_STEP_SUMMARY`.
  4. If `dead_count` is 0, stop with no branch and no pull request. If an earlier
     `cleanup/dead-projects` pull request is still open, close it with a comment saying no dead
     projects remain, for example because they became active or were added to the keep-list.
  5. Run `python3 scripts/projects_check.py` on the changed file. It must pass.
  6. If the open pull request's branch has commits that the bot did not write, leave it alone and
     comment the new report on it. This keeps a reviewer's edits from being force-pushed away.
     Otherwise, commit as `best-of update <actions@github.com>`, like the weekly workflow, and
     force-push to `cleanup/dead-projects`.
  7. With `gh` (preinstalled on the runners) and `GH_TOKEN: ${{ github.token }}`:
     - `gh pr create --base main --head cleanup/dead-projects --title "Remove dead projects: <YYYY-MM>" --body-file ...`
       when there is no open pull request from the branch.
     - `gh pr edit` with the new title and body when there is one.
- **Concurrency:** `concurrency: clean-dead-projects`, so a manual run and the scheduled run never
  overlap.
- A pull request opened with `GITHUB_TOKEN` triggers no other workflows. That is fine, because the
  repository has no pull request checks.

### 5. Documentation

- `.agents/rules-of-engagement.md`, Navigation: name the monthly `clean-dead-projects` workflow and
  `config/keep-dead.yaml` next to the weekly workflow.
- `CONTRIBUTING.md`: one paragraph saying dead projects (💀, more than 12 months without activity)
  are proposed for removal monthly, and how to ask to keep one.

## Verification

1. Run `just dead-projects --today 2026-12-11` against `history/2026-12-11_projects.csv`. It must
   report 24 projects (the 32 above, minus the 7 kept and `ja3`, which was replaced) and the 6
   unchecked entries listed above. `ja4` is missing from that snapshot and must come out as a
   warning.
2. Run `just dead-projects --today 2026-12-11 --apply` on a scratch branch. The `git diff` must
   only delete those entries' blocks. `just projects-check` must pass. Throw the result away.
3. Add a fake name, and then a name with no reason, to the keep-list. Each must fail the run.
   `--today 2027-01-31` must fail on the snapshot's age.
4. After merging, run the workflow by hand with `dry_run: true`, then once for real. Check the
   branch, the pull request body, and that a second manual run updates the same pull request.
5. `just agents-check` after changing `.agents/`.

## Hand-over

- The pull request that adds the script, keep-list, recipe, workflow and docs is titled
  `Add monthly dead-project cleanup` and closes #215. It removes no projects itself. The first
  removal pull request comes from the workflow.
- Not in scope:
  - Fixing the misspelled `github_id`s above.
  - Archived projects that still have recent pushes, such as `osohq/oso`, which the generator does
    not mark 💀.
