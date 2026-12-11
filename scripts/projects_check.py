"""Check projects.yaml for the mistakes best-of-generator does not report.

The generator drops a project without a warning when its source key is misspelled, such as
`github-id` or `github` for `github_id`, so this check fails on any key it does not know. It also
checks unique names and repositories, declared categories and labels, and the resource entries.
Needs PyYAML.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

try:
    import yaml
except ImportError:
    sys.exit("projects-check needs PyYAML: install it with `pip install pyyaml` or your package manager")

# The project properties of best-of-generator, documented and undocumented, from its README.
KEYS = {
    "name", "github_id", "gitlab_id", "category", "labels", "license", "description", "homepage",
    "docs_url", "resource", "group", "group_id", "show", "ignore", "star_count",
    "pypi_id", "conda_id", "npm_id", "dockerhub_id", "maven_id", "greasy_fork_id",
    "helm_id", "brew_id", "apt_id", "yum_id", "snap_id", "dnf_id", "yay_id",
}
PACKAGE_URL = re.compile(r"[a-z]+_url")
REPO = re.compile(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+")
HINTS = {"github": "github_id", "github-id": "github_id", "githubid": "github_id", "gitlab": "gitlab_id"}


def declared(data: dict, section: str, key: str, errors: list[str]) -> set[str]:
    ids: list[str] = [entry.get(key) for entry in data.get(section) or []]
    for duplicate in sorted({i for i in ids if ids.count(i) > 1}):
        errors.append(f"{section}: {key} {duplicate!r} is declared twice")
    return set(ids)


def check(data: dict) -> list[str]:
    errors: list[str] = []
    for section in ("categories", "labels", "projects"):
        if not isinstance(data.get(section), list):
            errors.append(f"{section}: missing or not a list")
    if errors:
        return errors
    categories = declared(data, "categories", "category", errors)
    labels = declared(data, "labels", "label", errors)
    names: dict[str, int] = {}
    repos: dict[str, int] = {}
    for index, project in enumerate(data["projects"]):
        where = f"projects[{index}] {project.get('name', '<no name>')!r}"
        for key in sorted(set(project) - KEYS):
            if not PACKAGE_URL.fullmatch(key):
                hint = f", did you mean {HINTS[key]}?" if key in HINTS else ""
                errors.append(f"{where}: unknown key {key!r}{hint}")
        name = project.get("name")
        if not isinstance(name, str) or not name.strip():
            errors.append(f"{where}: name missing")
        elif name.lower() in names:
            errors.append(f"{where}: name already used by projects[{names[name.lower()]}]")
        else:
            names[name.lower()] = index
        category = project.get("category")
        if category is None:
            errors.append(f"{where}: category missing")
        elif str(category).strip() not in categories:
            errors.append(f"{where}: category {category!r} is not declared under categories")
        project_labels = project.get("labels", [])
        if not isinstance(project_labels, list):
            errors.append(f"{where}: labels must be a list, such as [\"cncf\"]")
        else:
            for label in project_labels:
                if label not in labels:
                    errors.append(f"{where}: label {label!r} is not declared under labels")
        if project.get("resource") is True:
            if not project.get("homepage"):
                errors.append(f"{where}: a resource needs a homepage")
            continue
        repo_keys = [key for key in ("github_id", "gitlab_id") if key in project]
        if not repo_keys:
            errors.append(f"{where}: github_id missing, and the project is not a resource")
        for key in repo_keys:
            repo = str(project[key])
            if not REPO.fullmatch(repo):
                errors.append(f"{where}: {key} {repo!r} is not owner/repository")
            elif f"{key}:{repo.lower()}" in repos:
                errors.append(f"{where}: {key} {repo!r} already used by projects[{repos[f'{key}:{repo.lower()}']}]")
            else:
                repos[f"{key}:{repo.lower()}"] = index
    return errors


def main() -> int:
    path = Path(sys.argv[1] if len(sys.argv) > 1 else "projects.yaml")
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
    except yaml.YAMLError as error:
        print(f"{path}: {error}", file=sys.stderr)
        return 1
    errors = check(data if isinstance(data, dict) else {})
    for error in errors:
        print(f"{path}: {error}", file=sys.stderr)
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
