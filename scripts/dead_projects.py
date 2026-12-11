"""Find the dead (💀) projects in projects.yaml and, with --apply, remove them.

A project is dead by best-of-generator's own rule (src/best_of/generators/markdown_list.py): more
than `project_dead_months` (12 by default) calendar months since its `last_commit_pushed_at`, or
its `updated_at` when that is empty. The dates come from the newest history/<date>_projects.csv,
which the weekly update-best-of-list workflow writes, so this needs no token and no API calls.

Projects named in config/keep-dead.yaml are never proposed. Removal edits projects.yaml line by
line, so comments, key order and quoting stay as they are. Needs PyYAML.
"""

from __future__ import annotations

import argparse
import csv
import os
import re
import sys
from dataclasses import dataclass, field
from datetime import date, datetime, timezone
from pathlib import Path

try:
    import yaml
except ImportError:
    sys.exit("dead-projects needs PyYAML: install it with `pip install pyyaml` or your package manager")

DEFAULT_DEAD_MONTHS = 12
SNAPSHOT = re.compile(r"(\d{4}-\d{2}-\d{2})_projects\.csv")
ENTRY = re.compile(r"^  - ")
TOP_LEVEL = re.compile(r"^[^\s#]")
TRAILER = re.compile(r"^\s*(#.*)?$")


class CheckError(Exception):
    pass


@dataclass
class Candidate:
    name: str
    category: str
    url: str
    last_activity: date
    months: int
    stars: int


@dataclass
class Result:
    snapshot: Path
    dead_months: int
    dead: list[Candidate] = field(default_factory=list)
    kept: list[tuple[Candidate, str]] = field(default_factory=list)
    kept_alive: list[str] = field(default_factory=list)
    undated: list[str] = field(default_factory=list)
    unsnapshotted: list[str] = field(default_factory=list)


def diff_month(later: date, earlier: date) -> int:
    """Calendar months between two dates, as best-of-generator's utils.diff_month counts them."""
    return (later.year - earlier.year) * 12 + later.month - earlier.month


def latest_snapshot(history: Path, today: date, max_age_days: int) -> Path:
    snapshots = sorted(
        (date.fromisoformat(match.group(1)), path)
        for path in history.glob("*_projects.csv")
        if (match := SNAPSHOT.fullmatch(path.name))
    )
    if not snapshots:
        raise CheckError(f"{history}: no <date>_projects.csv snapshot found")
    taken, path = snapshots[-1]
    age = (today - taken).days
    if age > max_age_days:
        raise CheckError(
            f"{path}: the newest snapshot is {age} days old, more than {max_age_days}. "
            "Merge the pending weekly update pull requests first."
        )
    return path


def load_keep(path: Path, names: set[str]) -> dict[str, str]:
    if not path.exists():
        return {}
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or []
    if not isinstance(data, list):
        raise CheckError(f"{path}: must be a list of `name` and `reason` entries")
    keep: dict[str, str] = {}
    errors: list[str] = []
    for index, entry in enumerate(data):
        name = entry.get("name") if isinstance(entry, dict) else None
        reason = entry.get("reason") if isinstance(entry, dict) else None
        where = f"{path}: entry {index} {name!r}"
        if not isinstance(name, str) or not name.strip():
            errors.append(f"{where}: name missing")
            continue
        if name not in names:
            errors.append(f"{where}: no project with this name in projects.yaml")
        if not isinstance(reason, str) or not reason.strip():
            errors.append(f"{where}: reason missing")
        if name in keep:
            errors.append(f"{where}: listed twice")
        keep[name] = str(reason).strip()
    if errors:
        raise CheckError("\n".join(errors))
    return keep


def activity_date(row: dict[str, str]) -> date | None:
    value = (row.get("last_commit_pushed_at") or "").strip() or (row.get("updated_at") or "").strip()
    return date.fromisoformat(value[:10]) if value else None


def number(value: str | None) -> int:
    try:
        return int(float(value or 0))
    except ValueError:
        return 0


def evaluate(config: dict, snapshot: Path, keep: dict[str, str], today: date) -> Result:
    dead_months = int((config.get("configuration") or {}).get("project_dead_months") or DEFAULT_DEAD_MONTHS)
    result = Result(snapshot=snapshot, dead_months=dead_months)
    with snapshot.open(encoding="utf-8", newline="") as handle:
        rows = {row["name"]: row for row in csv.DictReader(handle)}
    for project in config["projects"]:
        name = project["name"]
        if project.get("resource") is True:
            continue
        row = rows.get(name)
        if row is None:
            result.unsnapshotted.append(name)
            continue
        last = activity_date(row)
        if last is None:
            result.undated.append(name)
            continue
        months = diff_month(today, last)
        if months <= dead_months:
            if name in keep:
                result.kept_alive.append(name)
            continue
        candidate = Candidate(
            name=name,
            category=str(project.get("category", "")),
            url=row.get("github_url") or f"https://github.com/{project.get('github_id', '')}",
            last_activity=last,
            months=months,
            stars=number(row.get("star_count")),
        )
        if name in keep:
            result.kept.append((candidate, keep[name]))
        else:
            result.dead.append(candidate)
    result.dead.sort(key=lambda c: (-c.months, c.name))
    return result


def entry_blocks(lines: list[str]) -> list[tuple[int, int, str]]:
    """The (start, end, name) of each entry under the top-level `projects:` key."""
    try:
        start = next(i for i, line in enumerate(lines) if line.rstrip() == "projects:")
    except StopIteration:
        raise CheckError("projects.yaml: no top-level `projects:` key") from None
    end = next((i for i in range(start + 1, len(lines)) if TOP_LEVEL.match(lines[i])), len(lines))
    starts = [i for i in range(start + 1, end) if ENTRY.match(lines[i])]
    blocks = []
    for first, last in zip(starts, starts[1:] + [end]):
        # Blank and comment lines before the next entry belong to it, not to this one.
        while last - 1 > first and TRAILER.match(lines[last - 1]):
            last -= 1
        entry = yaml.safe_load("".join(lines[first:last]))
        name = entry[0].get("name") if isinstance(entry, list) and isinstance(entry[0], dict) else None
        blocks.append((first, last, name))
    return blocks


def remove_entries(text: str, names: list[str]) -> str:
    lines = text.splitlines(keepends=True)
    blocks = entry_blocks(lines)
    drop: set[int] = set()
    for name in names:
        matches = [(first, last) for first, last, block_name in blocks if block_name == name]
        if len(matches) != 1:
            raise CheckError(f"projects.yaml: expected one entry named {name!r}, found {len(matches)}")
        drop.update(range(*matches[0]))
    updated = "".join(line for index, line in enumerate(lines) if index not in drop)
    before = {p["name"] for p in yaml.safe_load(text)["projects"]}
    after = {p["name"] for p in yaml.safe_load(updated)["projects"]}
    if before - after != set(names):
        raise CheckError(f"projects.yaml: removal changed {sorted(before - after)}, expected {sorted(names)}")
    return updated


def report(result: Result) -> str:
    out = [
        f"This removes {len(result.dead)} dead (💀) projects from `projects.yaml`: more than "
        f"{result.dead_months} months without a commit, by best-of-generator's rule.",
        "",
        "| Project | Category | Last activity | Idle months | Stars |",
        "| --- | --- | --- | ---: | ---: |",
    ]
    out += [
        f"| [{c.name}]({c.url}) | {c.category} | {c.last_activity} | {c.months} | {c.stars:,} |"
        for c in result.dead
    ]
    out += [
        "",
        "To keep a project, restore its entry in this pull request and add it to "
        "`config/keep-dead.yaml` with a reason, so it isn't proposed again.",
    ]
    if result.kept:
        out += ["", "<details><summary>Dead but kept by <code>config/keep-dead.yaml</code></summary>", ""]
        out += [f"- [{c.name}]({c.url}), {c.months} idle months: {reason}" for c, reason in result.kept]
        out += ["", "</details>"]
    notes = []
    if result.kept_alive:
        notes.append(
            "Active again, and can leave `config/keep-dead.yaml`: " + ", ".join(f"`{n}`" for n in result.kept_alive)
        )
    if result.undated:
        notes.append(
            "Could not be checked, no activity date in the snapshot (check the `github_id`): "
            + ", ".join(f"`{n}`" for n in result.undated)
        )
    if result.unsnapshotted:
        notes.append(
            "Not in the snapshot yet, added after the last weekly update: "
            + ", ".join(f"`{n}`" for n in result.unsnapshotted)
        )
    if notes:
        out += ["", "### Notes", ""] + [f"- {note}" for note in notes]
    out += [
        "",
        "---",
        f"Data: `{result.snapshot.as_posix()}`. Opened by the monthly `clean-dead-projects` workflow. "
        "The next run rebuilds this branch from `main` unless someone else has pushed to it.",
    ]
    return "\n".join(out) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--today", type=date.fromisoformat, default=datetime.now(timezone.utc).date())
    parser.add_argument("--max-age-days", type=int, default=14, help="the oldest snapshot accepted")
    parser.add_argument("--apply", action="store_true", help="remove the dead projects from projects.yaml")
    parser.add_argument("--report", type=Path, help="write the pull request body as Markdown here")
    parser.add_argument("--projects", type=Path, default=Path("projects.yaml"))
    parser.add_argument("--keep", type=Path, default=Path("config/keep-dead.yaml"))
    parser.add_argument("--history", type=Path, default=Path("history"))
    args = parser.parse_args()

    try:
        text = args.projects.read_text(encoding="utf-8")
        config = yaml.safe_load(text)
        names = {p["name"] for p in config["projects"]}
        keep = load_keep(args.keep, names)
        snapshot = latest_snapshot(args.history, args.today, args.max_age_days)
        result = evaluate(config, snapshot, keep, args.today)
        if args.apply and result.dead:
            args.projects.write_text(remove_entries(text, [c.name for c in result.dead]), encoding="utf-8")
    except CheckError as error:
        print(error, file=sys.stderr)
        return 1

    print(f"{snapshot.as_posix()}: {len(result.dead)} dead, {len(result.kept)} kept")
    for c in result.dead:
        print(f"  {c.name}: {c.months} months since {c.last_activity}, {c.url}")
    for name in result.undated:
        print(f"warning: {name}: no activity date in the snapshot", file=sys.stderr)
    for name in result.unsnapshotted:
        print(f"warning: {name}: not in the snapshot", file=sys.stderr)
    for name in result.kept_alive:
        print(f"warning: {name}: kept but no longer dead", file=sys.stderr)
    if args.report:
        args.report.write_text(report(result), encoding="utf-8")
    if os.environ.get("GITHUB_OUTPUT"):
        with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as output:
            output.write(f"dead_count={len(result.dead)}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
