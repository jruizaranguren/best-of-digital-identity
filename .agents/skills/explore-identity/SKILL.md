---
name: explore-identity
description: "Assess the open category issues and missing projects from `just identity-explorer` data: propose new, merged or split categories, project moves and projects to add, in a local report under .reports/."
---

# Explore identity categories and projects

The open issues labelled `category` propose new categories for the list. This skill reads the data
that `just identity-explorer` collects and writes an assessment: which categories to create, merge,
split or leave waiting, which listed projects would move, and which unlisted projects belong on the
list. The report is local and never committed. The skill changes nothing tracked: projects are
added with the `add-project` skill, and a category change is a separate request from the user.

The user improves this skill over several runs. Where the procedure and the data disagree, say so
in the report rather than working around it quietly.

## 1. Collect the data

- Run `just identity-explorer`, unless the user names an existing
  `.reports/identity-explorer/<date>.json`. `--issue <n>` limits the run to one issue, `--no-gaps`
  skips the search for existing categories, `--refresh` ignores the one-day cache. A first run takes
  a few minutes; a cached one takes seconds.
- Read each issue in full with `gh issue view <n> --comments`. The JSON keeps only the body, without
  its HTML comments, and later comments may change the scope.
- The script's settings, topic stoplist and extra topics per issue are in
  `config/identity-explorer.yaml`. Propose changes to it in the report when a topic is clearly
  noise or missing; edit it only when the user asks.
- The JSON is large. Read it by section with `python3` or `jq`, never whole:

```sh
J=.reports/identity-explorer/<date>.json
jq '.settings, .stats, .warnings' "$J"
jq '.categories[] | {category, title, projects, topics: .topics[:10]}' "$J"
jq '.issues[] | {number, title, body, unparsed, topics, topics_dropped}' "$J"
jq '.issues[] | {number, seeds: [.seeds[] | {github_id, found, linked_as, stars, listed, fails, topics}]}' "$J"
jq '[.candidates[] | select(.listed == null) | select(any(.found_by[]; .issue == 214))
    | {github_id, stars, description, topics, by: [.found_by[].topic]}]' "$J"
# Gap candidates: first those found by two or more topics, then the top 30 by stars of the rest.
jq '[.candidates[] | select(.listed == null) | select(any(.found_by[]; has("gap")))
    | {github_id, stars, description, n: ([.found_by[].topic] | unique | length), by: [.found_by[].topic]}]
    | (map(select(.n >= 2)), (map(select(.n < 2)) | sort_by(-.stars) | .[:30]))' "$J"
jq '[.listed[] | select((.fails // []) | length > 0) | {name, github_id, category, fails}]' "$J"
jq '.listed[] | select(.category == "ssi-agents") | {name, github_id, topics}' "$J"
```

### What the JSON holds

| Key | Content |
| --- | --- |
| `repository` | This repository's GitHub topics. |
| `settings` | Thresholds, the `active_since` date and the stoplist used. |
| `categories` | Each category with its subtitle, project count and topic profile, `[topic, count]` pairs from its listed projects. |
| `labels` | Each label with its project count. |
| `listed` | Every listed project with its category, labels, stars, last push, topics and threshold `fails`. `moved_to` marks a renamed repository. |
| `issues` | Per issue: `body`, `seeds` (the repositories it names, with `found`, `listed`, threshold `fails`, and `linked_as` when the issue links an old name), `unparsed` links, `topics` searched with their `sources` and `category_overlap`, and `topics_dropped` past the cap. |
| `gap_topics` | Topics searched for existing categories, from this repository's topics and each category's profile. |
| `searches` | Per topic: query, total hits, how many were kept, and whether the top-N cut `truncated` it. |
| `candidates` | Every repository found, sorted by how many topics found it, then stars. `found_by` names the issue or gap and topic. `listed` is the current entry or null; a `match` field in it means the entry was matched by name because its listed `github_id` is not found, so confirm it by hand. |
| `warnings` | Missing and moved repositories, unknown issues and truncated searches. |

## 2. Judge relevance, not tags

A topic tag is a lead, not a verdict. The list covers *digital identity*: identifying, authenticating
and authorising people and machines, credentials, and the cryptography and privacy techniques that
serve them. For every candidate, read the description and topics and ask whether an identity
practitioner would look for it here.

- A general ZKP virtual machine, a blockchain rollup or an FHE compiler may tag `zero-knowledge`
  and still be off-list. A ZK credential library or an anonymous-credential scheme is on-list.
- An OSINT tool is on-list only when it is about a person's identity footprint: username and
  account discovery, identity exposure, breach lookup. General reconnaissance, network scanning and
  threat intelligence are off-list.
- A wallet is on-list when it holds identity credentials (EUDI, mdoc, verifiable credentials), not
  when it only holds cryptocurrency.
- Awesome lists and tutorials are resources at most. Say so rather than rating them as projects.

Search truncation matters: a `truncated` topic only shows its most-starred repositories. When a
category's size depends on it, say the count is a lower bound.

## 3. Assess each issue

For each open `category` issue:

1. **Intent.** Restate the scope from the issue body in one or two sentences, including the
   user's own doubts (for example #216 "still thinking on this").
2. **Evidence.** The seeds (found, listed, failing thresholds), the topics searched, the
   `unparsed` links followed up by hand when they matter (an organisation link may hide several
   repositories), and the on-topic candidates that pass the thresholds.
3. **Overlap.** Use `category_overlap` and the listed seeds to say which existing categories the
   proposal cuts into, and by how much.
4. **Recommendation:** one of
   - **create**, with a proposed `category` id, `title` and `subtitle` in the style of
     `projects.yaml`, and the projects it would start with;
   - **merge** into an existing category, possibly widening that category's subtitle;
   - **split** into narrower categories, each with its own proposal;
   - **wait**, with what is missing (too few on-topic projects, unclear scope).

   A new category needs at least five on-topic projects that pass the thresholds, counting listed
   projects that would move. Fewer is a reason to merge or wait, stated as such.

## 4. Assess the existing structure

From the category profiles, the listed projects and the proposals above:

- **Moves.** Listed projects that would fit a new or another existing category better, each with
  its current category, the target and a one-line reason.
- **Merges.** Existing categories that overlap so much that they would read better as one, for
  example `ssi-agents` and `ssi-sdks` once wallets have their own category. Give the shared topics
  and the projects affected.
- **Housekeeping found on the way.** Moved or missing repositories from `warnings` (a `github_id`
  to update), listed projects that fail the thresholds. List them; they are separate changes.

## 5. Rate the unlisted candidates

For the unlisted seeds of each issue, which a topic search may have missed, and the unlisted
candidates found by issue topics and by gap topics:

- **Include:** the target category (existing or proposed), and one line on why.
- **Exclude:** one line on why, grouped when many share a reason ("blockchain ZK rollups").
- **Ask ❓:** when two categories fit equally or the relevance is borderline.

Rate every unlisted candidate found by an issue topic. Gap candidates can be many; rate the ones
found by two or more topics, and the top 30 by stars of the rest, and say how many went unrated.

## 6. Write the report

Write `.reports/explore-identity/<date>.md`, with `<date>` the date of the input JSON. If the file
exists, add a suffix (`-2`, `-3`) instead of overwriting it, so runs can be compared.

```markdown
# Identity exploration, <date>

Input: `.reports/identity-explorer/<date>.json` (<n> candidates, <n> searches, settings ...)

## Summary
| Issue | Recommendation | Proposed id | On-topic projects | Moves |

## #<n> <title>
Intent, evidence, overlap, recommendation, proposed category entry (yaml), projects table.

## Existing structure
Moves, merges, housekeeping.

## Candidates for existing categories
| Repository | Stars | Category | Verdict | Reason |

## Excluded
Grouped reasons with the repositories.

## Questions ❓
## Notes for the next run
Stoplist or extra-topic changes for config/identity-explorer.yaml, and weak points of this skill
noticed in this run.
```

- Link every repository as `[owner/name](https://github.com/owner/name)`.
- Proposed category entries use the `projects.yaml` form:

```yaml
  - category: wallets
    title: Digital Identity Wallets
    subtitle: ...
```

## 7. Hand over

- Tell the user the report path, the recommendation per issue, the counts of moves, merges and
  projects to include, and the questions ❓.
- Check `git status`: the run must leave nothing to commit.
- Next steps are the user's to choose: adding projects with `add-project`, a category change in
  `projects.yaml`, comments on the issues, or edits to this skill and to
  `config/identity-explorer.yaml`.
