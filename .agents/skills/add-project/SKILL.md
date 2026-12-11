---
name: add-project
description: "Add a project to the best-of list in projects.yaml: vet it, pick its category and labels, and check the entry."
---

# Add a project

A project enters the list as one entry in `projects.yaml`. The weekly `update-best-of-list` workflow
collects its metadata and regenerates `README.md`, `latest-changes.md` and `history/`, which are
never edited by hand. `CONTRIBUTING.md` documents the project properties.

The user gives a GitHub URL, an `owner/repository` id or a project name. Several projects are
added one at a time, each through the whole procedure.

## 1. Rule out a duplicate

- Search `projects.yaml` for the `github_id` and the name, ignoring case:
  `grep -in '<owner>/<repository>\|name: <name>' projects.yaml`.
- Search the open issues for a suggestion of the same project, with the GitHub MCP server or
  `gh issue list --search '<name>'`. An open issue is linked in the pull request, which closes it.
- A project already listed stops the procedure. Tell the user where it is.

## 2. Vet the repository

Read the repository with the GitHub MCP server, or with
`gh repo view <owner>/<repository> --json name,description,stargazerCount,isArchived,isFork,licenseInfo,pushedAt,homepageUrl,repositoryTopics`.

The generator hides a project that misses its thresholds, so a project that misses one is worth
adding only for a stated reason:

| Check | Threshold | Why |
| --- | --- | --- |
| Stars | 100 or more | `min_stars` defaults to 100. |
| Last push | Within 12 months | An older project is marked dead (💀). |
| Archived | No | An archived project is dead. |
| Fork | No | The list ranks the upstream project. |
| Topic | Digital identity | The list covers identity, authentication, authorization, credentials and their cryptography. |

The list allows every license, so the license is reported but never blocks. A project that fails a
check goes back to the user with the numbers and the question ❓ of whether to add it anyway.
`show: true` forces a hidden project into the list, and is set only when the user asks for it.

## 3. Pick the category and the labels

- `category` is one id from the `categories` section of `projects.yaml`. Match the project to the
  category `subtitle`, not only the title. Two categories that fit equally go to the user as a
  question ❓.
- `labels` holds ids from the `labels` section, each naming the foundation or organization that
  hosts the project, such as `cncf` for a CNCF project. Most projects carry no label.
- A new category or label is a change to the list's structure. Propose it to the user rather than
  adding it on the way.

## 4. Find the package ids

Add a package id only after confirming the package exists under that exact id and belongs to the
project, from the repository's README or the registry page. A wrong id merges another package's
downloads into the ranking.

| Key | Registry | Example |
| --- | --- | --- |
| `pypi_id` | PyPI | `webauthn` |
| `npm_id` | npm, quoted when scoped because YAML reserves `@` | `"@casl/ability"` |
| `dockerhub_id` | Docker Hub, or another registry with its host | `ghcr.io/zitadel/zitadel` |
| `maven_id` | Maven Central | `com.webauthn4j:webauthn4j-core` |
| `conda_id` | conda, with the channel when it is not the default | `conda-forge/tensorflow` |
| `helm_id` | Helm chart repository | `https://charts.zitadel.com` |

## 5. Write the entry

Append the entry at the end of the `projects` list, which is in insertion order rather than
grouped. Two-space indentation, keys in this order, inline label lists:

```yaml
  - name: keycloak
    github_id: keycloak/keycloak
    category: idp
    labels: ["cncf"]
    dockerhub_id: quay.io/keycloak/keycloak
```

- `name` is the repository name in lower case unless the project is known by another name. It is
  unique on the list.
- The key is `github_id`, with an underscore. The generator silently drops a project whose key is
  misspelled, such as `github-id` or `github`.
- `description` and `license` override what GitHub reports. Leave them out unless GitHub's value is
  missing or wrong.
- An organization or community with no single repository is a resource in the `groups` category:
  `name`, `homepage`, `description`, `category: groups` and `resource: True`, with no `github_id`.

## 6. Check and hand over

- Run `just projects-check` and fix every error it reports for the new entry.
- Report the entry, the vetting numbers from step 2 and any id left out on purpose.
- When the user asks for a commit or a pull request, use one per project, titled
  `Add project: <name>`, from a branch other than `main`. The rendered list changes on the next
  weekly update, not in the pull request.
