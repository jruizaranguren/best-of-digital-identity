# Identity explorer: topic data and a category assessment skill

| Field | Value |
| --- | --- |
| Issues | [#214 Digital Id Wallets](https://github.com/jruizaranguren/best-of-digital-identity/issues/214), [#216 Privacy-preserving identity](https://github.com/jruizaranguren/best-of-digital-identity/issues/216), [#217 OSINT](https://github.com/jruizaranguren/best-of-digital-identity/issues/217) |
| Opened | 2026-12-11 |
| Status | Implemented on 2026-12-11, not committed |

## Goal

Two pieces that work together, run locally:

1. **A script** collects data: the topics of this repository, the topics of every listed project,
   the topics of the repositories named in the open `category` issues, and the GitHub projects
   found under the topics that those issues point to. It writes one machine-readable file.
2. **A skill, `explore-identity`,** reads that file and writes an assessment: whether each proposed
   category should be created, with which id, title and subtitle, which projects would go in it,
   and which projects missing from the list fit an existing category.

Reports are local and never committed. They go to `.reports/`, which git ignores. The user improves
the skill over several runs, so the script's output stays stable and the skill carries the judgment.

## Facts checked on 2026-12-11

- `gh` is logged in. The history CSVs carry no GitHub topics, so topics need the GitHub API.
- This repository has 20 topics (`authentication`, `digital-identity`, `ssi`, `verifiable-credentials`,
  `webauthn`, `pki`, ...).
- The three open `category` issues list GitHub URLs (#214, #216) or a topic page,
  `https://github.com/topics/osint` (#217). #216 is still undecided between ZKP, homomorphic
  encryption and a wider privacy category.
- Some #214 examples are already listed (`credo-ts`, `waltid-identity`, `procivis-one-core`,
  `procivis-one-wallet`), under `ssi-agents` or `ssi-sdks`. A wallets category would overlap them.
- Topic searches are large: `topic:osint stars:>100` gives 768 repositories, `topic:eudi-wallet` 105.
  Topics from seed repositories include generic ones (`typescript`, `react-native`) that must be
  filtered out.

## Design

### 1. Script `scripts/identity_explorer.py`

Python 3.9+, standard library plus PyYAML, like the other scripts. GitHub access goes through
`gh api graphql`, so it needs no new dependency and no token handling: the user's `gh` login is used.

**Inputs**

- `projects.yaml`: categories, labels and the `github_id` of every project.
- This repository's topics (`gh repo view --json repositoryTopics`).
- Open issues labelled `category` (`gh issue list --label category`), parsed for
  `github.com/<owner>/<repo>` links and `github.com/topics/<topic>` links. Organisation links
  (`github.com/matter-labs`) and non-GitHub links (the #216 PDF) are reported as unparsed, not dropped
  silently.
- `config/identity-explorer.yaml`, committed: a stoplist of generic topics (languages, frameworks,
  `hacktoberfest`, ...), extra seed topics per issue, and the thresholds below.

**Steps**

1. **Listed projects.** Fetch topics, stars, last push, archived and fork flags for every
   `github_id`, batched in GraphQL queries of ~50 aliases. Missing or renamed repositories are
   reported.
2. **Topic profile per category.** Count topics per existing category, so the skill can see what
   each category already covers and where the issue topics fall.
3. **Seeds per issue.** Fetch the same fields for every repository named in each issue, mark which
   are already listed and in which category.
4. **Topic expansion.** For each issue, the `topics/<x>` links and the config extras are always
   searched. On top of them, up to `max_seed_topics` (default 10) seed topics shared by at least
   `min_seed_share` seeds, minus the stoplist, ranked by how many seeds share them; the rest are
   reported as dropped. Topics shared with existing categories are flagged as overlap.
5. **Discovery.** For each candidate topic, search `topic:<x> stars:>=100 archived:false fork:false
   pushed:>=<today-12 months>`, top N by stars (default 30). The thresholds match the
   `add-project` vetting rules, so every candidate is addable without exceptions.
6. **Gap search for existing categories.** The same discovery over this repository's own topics
   and the most frequent topics of each existing category, for projects that fit an existing
   category and are missing from the list. Each candidate records whether it was found for an
   issue, for a category gap, or both.

**Output**

- `.reports/identity-explorer/<date>.json`: one document with `repository_topics`,
  `categories` (with topic profiles), `issues` (seeds, unparsed links, candidate topics, overlap),
  `candidates` (repository, stars, last push, topics, found by which topics, already listed or not)
  and `warnings`.
- API responses are cached in `.reports/cache/`, one day by default (`--refresh` to bypass), so
  the skill can be iterated without hitting the search rate limit (30 requests per minute).
- Options: `--today`, `--issue N` (repeatable, to explore one issue), `--top N`, `--min-stars`,
  `--refresh`, `--out PATH`.

**Justfile**

```just
# Collect topics and candidate projects for the open category issues into .reports/
identity-explorer *args:
    python3 scripts/identity_explorer.py {{args}}
```

### 2. Skill `.agents/skills/explore-identity/SKILL.md`

Frontmatter `name: explore-identity` and a `description` that says when to load it. The procedure:

1. Run `just identity-explorer` unless the user names an existing JSON file. Read the JSON; read
   the issues themselves for the user's intent.
2. **Per issue, assess the category.**
   - Scope: what fits and what does not, using the issue text and the candidate topics.
   - Overlap with existing categories, by topic profile and by already-listed seeds. Name the
     listed projects that would move to the new category, each with a reason.
   - Size: how many candidates pass the thresholds and are on-topic for *digital identity*, not
     only on the topic tag. A general ZKP VM or an OSINT scraper may tag well and still be off-list.
   - Recommendation: create, merge into an existing category, split (for example #216 into ZKP and
     homomorphic encryption) or wait. For "create", a proposed `category` id, `title` and
     `subtitle` in the `projects.yaml` style.
3. **Existing structure.** Using the topic profiles, propose changes to the current categories:
   collapsing two that overlap heavily (for example `ssi-agents` and `ssi-sdks` if wallets get their
   own category), and moving listed projects that fit another category better. Each proposal names
   the projects affected and the reason.
4. **Per candidate, a verdict:** include (category, reason), exclude (reason), or ask the user ❓.
   Duplicates are checked against `projects.yaml` by `github_id`, ignoring case.
5. **Write the report** to `.reports/explore-identity/<date>.md`: a summary table per issue, the
   candidate tables, the open questions, and the input JSON it used.
6. **Hand over.** The skill changes nothing tracked. Adding a project goes through `add-project`;
   a new category is a separate change the user asks for.

### 3. Repository changes

- `.gitignore`: add `.reports/`.
- `.agents/rules-of-engagement.md`, Navigation: one line naming `.reports/` as local, ignored output.
- `just agents-check` after adding the skill.

## Verification

1. `just identity-explorer` writes the JSON. It lists `credo-ts`, `waltid-identity`,
   `procivis-one-core` and `procivis-one-wallet` as already-listed #214 seeds, `osint` as a #217
   candidate topic, and `github.com/matter-labs` and the #216 PDF as unparsed.
2. A second run within a day makes no search requests (cache hit).
3. No candidate in the JSON is archived, a fork, under 100 stars or idle for 12 months.
4. `git status` stays clean after a full run of the script and the skill.
5. `just agents-check` passes.

## Decisions

Decided with the user on 2026-12-11:

1. **Tags:** both this repository's GitHub topics, as discovery seeds, and the `categories` and
   `labels` of `projects.yaml`, as the structure under assessment.
2. **Script:** `scripts/identity_explorer.py`, run with `just identity-explorer`, like the other
   scripts.
3. **Existing projects:** the skill proposes moving listed projects into new categories, and may
   propose collapsing existing categories. It only proposes; nothing tracked is edited.
4. **Discovery:** for the issue categories and for gaps in the existing categories.
