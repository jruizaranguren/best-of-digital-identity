"""Collect GitHub topics and candidate projects for the open category issues into .reports/.

The explore-identity skill reads the JSON this writes. The script gathers data and makes no
judgment: this repository's topics, the categories and labels of projects.yaml with the topics of
every listed project, the repositories and topic links in the open issues labelled `category`, and
the repositories found by searching the topics of those issues and of the existing categories.

GitHub is read through `gh api graphql`, with the user's `gh` login. Answers are cached in
.reports/cache/identity-explorer/ for a day, so reruns are cheap. Settings, the topic stoplist and
extra topics per issue live in config/identity-explorer.yaml. Needs PyYAML.
"""

from __future__ import annotations

import argparse
import calendar
import hashlib
import json
import re
import subprocess
import sys
import time
from collections import Counter
from datetime import date, datetime, timezone
from pathlib import Path

try:
    import yaml
except ImportError:
    sys.exit("identity-explorer needs PyYAML: install it with `pip install pyyaml` or your package manager")

REPO_FIELDS = """
    nameWithOwner url description stargazerCount pushedAt isArchived isFork
    repositoryTopics(first: 50) { nodes { topic { name } } }
"""
SEARCH_QUERY = """
query($q: String!, $n: Int!) {
  search(query: $q, type: REPOSITORY, first: $n) {
    repositoryCount
    nodes { ... on Repository { %s } }
  }
}
""" % REPO_FIELDS
BATCH = 50
RETRIES = 2
URL = re.compile(r"https?://[^\s)\]>\"'`]+")
GITHUB = re.compile(r"https?://(?:www\.)?github\.com/(.*)", re.IGNORECASE)
NAME = re.compile(r"[A-Za-z0-9_.-]+")
COMMENT = re.compile(r"<!--.*?-->", re.DOTALL)
# First path segments of github.com that are pages, not owners.
RESERVED = {
    "about", "apps", "codespaces", "collections", "contact", "copilot", "customer-stories",
    "enterprise", "events", "explore", "features", "issues", "login", "marketplace", "new",
    "notifications", "orgs", "pricing", "pulls", "readme", "resources", "search", "security",
    "settings", "solutions", "sponsors", "team", "trending", "users",
}
DEFAULTS = {
    "min_stars": 100, "idle_months": 12, "top": 30, "max_seed_topics": 10,
    "min_seed_share": 2, "category_topics": 5, "min_category_share": 3,
}
PROFILE_SIZE = 25


class ExplorerError(Exception):
    pass


class GitHub:
    """`gh` calls with a file cache: one file per repository and one per search."""

    def __init__(self, cache: Path, max_age_seconds: float, refresh: bool) -> None:
        self.cache = cache
        self.max_age = max_age_seconds
        self.refresh = refresh
        self.requests = 0
        self.cache_hits = 0

    def _read(self, path: Path):
        if self.refresh or not path.exists() or time.time() - path.stat().st_mtime > self.max_age:
            return None
        self.cache_hits += 1
        return json.loads(path.read_text(encoding="utf-8"))

    def _write(self, path: Path, value) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(value), encoding="utf-8")

    def run(self, args: list[str]) -> tuple[int, str, str]:
        try:
            done = subprocess.run(["gh", *args], capture_output=True, text=True, check=False)
        except FileNotFoundError:
            raise ExplorerError("identity-explorer needs the GitHub CLI `gh`, logged in with `gh auth login`")
        self.requests += 1
        return done.returncode, done.stdout, done.stderr

    def json(self, args: list[str]):
        code, out, err = self.run(args)
        if code:
            raise ExplorerError(f"gh {' '.join(args[:3])}: {err.strip()}")
        return json.loads(out)

    def graphql(self, query: str, variables: dict) -> dict:
        args = ["api", "graphql", "-f", f"query={query}"]
        for key, value in variables.items():
            args += ["-F" if isinstance(value, int) else "-f", f"{key}={value}"]
        for attempt in range(RETRIES + 1):
            _, out, err = self.run(args)
            try:
                answer = json.loads(out)
            except json.JSONDecodeError:
                answer = None
            if answer and answer.get("data") is not None:
                return answer
            if "rate limit" in (err + out).lower() and attempt < RETRIES:
                print("GitHub rate limit, waiting 60 s", file=sys.stderr)
                time.sleep(60)
                continue
            raise ExplorerError(f"gh api graphql: {(err or out).strip()}")
        raise AssertionError("unreachable")

    def repositories(self, ids: list[str]) -> dict[str, dict | None]:
        """Map each `owner/name`, lower case, to its record, or None when GitHub doesn't know it."""
        found: dict[str, dict | None] = {}
        missing: list[str] = []
        for repo in dict.fromkeys(i.lower() for i in ids):
            cached = self._read(self.cache / "repos" / f"{repo.replace('/', '__')}.json")
            if cached is None:
                missing.append(repo)
            else:
                found[repo] = cached["record"]
        for start in range(0, len(missing), BATCH):
            chunk = missing[start:start + BATCH]
            parts = []
            for index, repo in enumerate(chunk):
                owner, name = repo.split("/")
                parts.append(f"r{index}: repository(owner: {json.dumps(owner)}, name: {json.dumps(name)}) {{{REPO_FIELDS}}}")
            data = self.graphql("query {\n" + "\n".join(parts) + "\n}", {})["data"]
            for index, repo in enumerate(chunk):
                node = data.get(f"r{index}")
                found[repo] = record(node) if node else None
                self._write(self.cache / "repos" / f"{repo.replace('/', '__')}.json", {"record": found[repo]})
        return found

    def search(self, query: str, top: int) -> dict:
        key = hashlib.sha256(f"{query}|{top}".encode()).hexdigest()[:24]
        path = self.cache / "search" / f"{key}.json"
        cached = self._read(path)
        if cached is not None:
            return cached
        data = self.graphql(SEARCH_QUERY, {"q": query, "n": top})["data"]["search"]
        result = {
            "query": query,
            "total": data["repositoryCount"],
            "repos": [record(node) for node in data["nodes"] if node],
        }
        self._write(path, result)
        return result


def record(node: dict) -> dict:
    return {
        "github_id": node["nameWithOwner"],
        "url": node["url"],
        "description": node.get("description") or "",
        "stars": node["stargazerCount"],
        "pushed_at": (node.get("pushedAt") or "")[:10] or None,
        "archived": node["isArchived"],
        "fork": node["isFork"],
        "topics": [n["topic"]["name"] for n in node["repositoryTopics"]["nodes"]],
    }


def months_before(day: date, months: int) -> date:
    year, month = divmod(day.year * 12 + day.month - 1 - months, 12)
    month += 1
    return date(year, month, min(day.day, calendar.monthrange(year, month)[1]))


def threshold_failures(repo: dict, thresholds: dict, cutoff: date) -> list[str]:
    failures = []
    if repo["stars"] < thresholds["min_stars"]:
        failures.append(f"{repo['stars']} stars, under {thresholds['min_stars']}")
    if not repo["pushed_at"] or repo["pushed_at"] < cutoff.isoformat():
        failures.append(f"last push {repo['pushed_at']}, before {cutoff.isoformat()}")
    if repo["archived"]:
        failures.append("archived")
    if repo["fork"]:
        failures.append("fork")
    return failures


def parse_links(body: str) -> tuple[list[str], list[str], list[dict]]:
    """Split an issue body into repository ids, topic names and links that are neither."""
    repos, topics, unparsed = [], [], []
    for url in URL.findall(COMMENT.sub("", body)):
        # Trailing punctuation and Markdown emphasis, as GitHub's autolinker drops them.
        url = url.rstrip(".,;:!?*_~")
        match = GITHUB.match(url)
        if not match:
            unparsed.append({"url": url, "reason": "not a GitHub link"})
            continue
        parts = [p for p in re.split(r"[/?#]", match.group(1)) if p]
        if len(parts) >= 2 and parts[0].lower() == "topics":
            topics.append(parts[1].lower())
        elif not parts or parts[0].lower() in RESERVED:
            unparsed.append({"url": url, "reason": "a GitHub page, not a repository"})
        elif len(parts) == 1:
            unparsed.append({"url": url, "reason": "an organisation or user, not a repository"})
        else:
            name = parts[1].removesuffix(".git")
            if NAME.fullmatch(parts[0]) and NAME.fullmatch(name):
                repos.append(f"{parts[0]}/{name}")
            else:
                unparsed.append({"url": url, "reason": "not a repository id"})
    unique = list({r.lower(): r for r in reversed(repos)}.values())[::-1]
    return unique, list(dict.fromkeys(topics)), unparsed


def load_config(path: Path) -> dict:
    if not path.exists():
        raise ExplorerError(f"{path}: missing")
    config = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    unknown = set(config.get("thresholds") or {}) - set(DEFAULTS)
    if unknown:
        raise ExplorerError(f"{path}: unknown thresholds {sorted(unknown)}")
    return {
        "thresholds": {**DEFAULTS, **(config.get("thresholds") or {})},
        "stoplist": sorted({str(t).lower() for t in config.get("stoplist") or []}),
        "issues": {int(k): v or {} for k, v in (config.get("issues") or {}).items()},
    }


def explore(args: argparse.Namespace, github: GitHub) -> dict:
    config = load_config(args.config)
    thresholds = config["thresholds"]
    if args.top is not None:
        thresholds["top"] = args.top
    if args.min_stars is not None:
        thresholds["min_stars"] = args.min_stars
    stop = set(config["stoplist"])
    cutoff = months_before(args.today, thresholds["idle_months"])
    warnings: list[str] = []

    # This repository and projects.yaml.
    own = github.json(["repo", "view", "--json", "nameWithOwner,description,repositoryTopics"])
    own_id = own["nameWithOwner"]
    own_topics = [t["name"] for t in own.get("repositoryTopics") or []]
    data = yaml.safe_load(args.projects.read_text(encoding="utf-8"))
    projects = data["projects"]
    with_github = [p for p in projects if p.get("github_id")]
    records = github.repositories([p["github_id"] for p in with_github])

    listed: list[dict] = []
    listed_by_id: dict[str, dict] = {}
    unresolved: dict[str, dict] = {}
    for project in projects:
        entry = {
            "name": project["name"],
            "github_id": project.get("github_id"),
            "category": project.get("category"),
            "labels": project.get("labels") or [],
            "resource": bool(project.get("resource")),
        }
        if project.get("github_id"):
            repo = records.get(project["github_id"].lower())
            if repo is None:
                warnings.append(f"listed {project['name']}: {project['github_id']} not found on GitHub")
            else:
                if repo["github_id"].lower() != project["github_id"].lower():
                    warnings.append(f"listed {project['name']}: {project['github_id']} moved to {repo['github_id']}")
                    entry["moved_to"] = repo["github_id"]
                    listed_by_id[repo["github_id"].lower()] = entry
                entry.update({k: repo[k] for k in ("stars", "pushed_at", "archived", "fork", "topics")})
                entry["fails"] = threshold_failures(repo, thresholds, cutoff)
            listed_by_id[project["github_id"].lower()] = entry
            if repo is None:
                # A wrong github_id hides the real repository; match it by name instead.
                unresolved[project["github_id"].split("/")[-1].lower()] = entry
                unresolved[project["name"].lower()] = entry
        listed.append(entry)

    profiles: dict[str, Counter] = {c["category"]: Counter() for c in data["categories"]}
    for entry in listed:
        profiles.setdefault(entry["category"], Counter()).update(t.lower() for t in entry.get("topics", []))
    categories = []
    for category in data["categories"]:
        members = [e for e in listed if e["category"] == category["category"]]
        categories.append({
            "category": category["category"],
            "title": category.get("title"),
            "subtitle": category.get("subtitle"),
            "projects": len(members),
            "with_topics": sum(1 for e in members if e.get("topics")),
            "topics": profiles[category["category"]].most_common(PROFILE_SIZE),
        })
    labels = [
        {
            "label": label["label"],
            "name": label.get("name"),
            "url": label.get("url"),
            "projects": sum(1 for e in listed if label["label"] in e["labels"]),
        }
        for label in data.get("labels") or []
    ]

    def overlap(topic: str) -> dict[str, int]:
        return {c: n[topic] for c, n in profiles.items() if n[topic]}

    def listed_as(repo_id: str) -> dict | None:
        entry = listed_by_id.get(repo_id.lower())
        if entry:
            return {"name": entry["name"], "category": entry["category"]}
        entry = unresolved.get(repo_id.split("/")[-1].lower())
        if entry:
            return {
                "name": entry["name"], "category": entry["category"],
                "match": f"by name: listed github_id {entry['github_id']} is not found on GitHub",
            }
        return None

    # The open category issues.
    raw_issues = github.json([
        "issue", "list", "--label", "category", "--state", "open", "--limit", "100",
        "--json", "number,title,url,body",
    ])
    if args.issue:
        raw_issues = [i for i in raw_issues if i["number"] in args.issue]
        for number in sorted(set(args.issue) - {i["number"] for i in raw_issues}):
            warnings.append(f"issue #{number}: not an open issue labelled category")
    for number in sorted(set(config["issues"]) - {i["number"] for i in raw_issues}):
        if not args.issue:
            warnings.append(f"config issue {number}: not an open issue labelled category")

    issues = []
    searches: dict[str, list[dict]] = {}  # topic -> where it was asked from
    for raw in sorted(raw_issues, key=lambda i: i["number"]):
        number = raw["number"]
        repo_ids, topic_links, unparsed = parse_links(raw["body"] or "")
        seed_records = github.repositories(repo_ids)
        seeds = []
        seed_topics: Counter = Counter()
        seen: set[str] = set()
        for repo_id in repo_ids:
            repo = seed_records.get(repo_id.lower())
            if repo is None:
                seeds.append({"github_id": repo_id, "found": False})
                warnings.append(f"issue #{number}: {repo_id} not found on GitHub")
                continue
            if repo["github_id"].lower() in seen:
                continue
            seen.add(repo["github_id"].lower())
            seed_topics.update({t.lower() for t in repo["topics"]})
            moved = {}
            if repo["github_id"].lower() != repo_id.lower():
                warnings.append(f"issue #{number}: {repo_id} moved to {repo['github_id']}")
                moved = {"linked_as": repo_id}
            seeds.append({
                **repo,
                **moved,
                "found": True,
                "listed": listed_as(repo_id) or listed_as(repo["github_id"]),
                "fails": threshold_failures(repo, thresholds, cutoff),
            })

        extra = [str(t).lower() for t in config["issues"].get(number, {}).get("extra_topics") or []]
        sources: dict[str, list[str]] = {}
        for topic in topic_links:
            sources.setdefault(topic, []).append("issue-link")
        for topic in extra:
            sources.setdefault(topic, []).append("config")
        ranked = [
            t for t, n in sorted(seed_topics.items(), key=lambda tn: (-tn[1], tn[0]))
            if n >= thresholds["min_seed_share"] and t not in stop and t not in sources
        ]
        for topic in ranked[:thresholds["max_seed_topics"]]:
            sources.setdefault(topic, []).append("seeds")
        dropped = ranked[thresholds["max_seed_topics"]:]
        topics = []
        for topic, origin in sources.items():
            topics.append({
                "topic": topic,
                "sources": origin,
                "seed_count": seed_topics[topic],
                "category_overlap": overlap(topic),
            })
            searches.setdefault(topic, []).append({"issue": number})
        issues.append({
            "number": number,
            "title": raw["title"],
            "url": raw["url"],
            "body": COMMENT.sub("", raw["body"] or "").strip(),
            "seeds": seeds,
            "topic_links": topic_links,
            "unparsed": unparsed,
            "seed_topics": [
                [t, n] for t, n in sorted(seed_topics.items(), key=lambda tn: (-tn[1], tn[0])) if t not in stop
            ],
            "topics": topics,
            "topics_dropped": dropped,
        })

    # Gap search over this repository's topics and each category's most shared topics.
    gap_topics: dict[str, list[str]] = {}
    if not args.no_gaps:
        for topic in own_topics:
            if topic.lower() not in stop:
                gap_topics.setdefault(topic.lower(), []).append("repository")
        for category in categories:
            picked = [
                t for t, n in category["topics"]
                if n >= thresholds["min_category_share"] and t not in stop
            ][:thresholds["category_topics"]]
            for topic in picked:
                gap_topics.setdefault(topic, []).append(f"category:{category['category']}")
        for topic, origin in gap_topics.items():
            searches.setdefault(topic, []).append({"gap": origin})

    # One search per topic, shared by issues and gaps.
    qualifiers = (
        f"stars:>={thresholds['min_stars']} archived:false fork:false "
        f"pushed:>={cutoff.isoformat()} sort:stars-desc"
    )
    search_summary = {}
    candidates: dict[str, dict] = {}
    for topic, askers in searches.items():
        result = github.search(f"topic:{topic} {qualifiers}", thresholds["top"])
        search_summary[topic] = {
            "query": result["query"],
            "total": result["total"],
            "returned": len(result["repos"]),
            "truncated": result["total"] > len(result["repos"]),
            "asked_by": askers,
        }
        for repo in result["repos"]:
            if repo["github_id"].lower() == own_id.lower():
                continue
            candidate = candidates.setdefault(repo["github_id"].lower(), {
                **repo,
                "listed": listed_as(repo["github_id"]),
                "seed_of": [],
                "found_by": [],
                "fails": threshold_failures(repo, thresholds, cutoff),
            })
            for asker in askers:
                candidate["found_by"].append({**asker, "topic": topic})
    for issue in issues:
        for seed in issue["seeds"]:
            if seed["found"] and seed["github_id"].lower() in candidates:
                seed_of = candidates[seed["github_id"].lower()]["seed_of"]
                if issue["number"] not in seed_of:
                    seed_of.append(issue["number"])

    def rank(candidate: dict) -> tuple:
        return (-len({f["topic"] for f in candidate["found_by"]}), -candidate["stars"], candidate["github_id"].lower())

    ordered = sorted(candidates.values(), key=rank)
    truncated = [t for t, s in search_summary.items() if s["truncated"]]
    if truncated:
        warnings.append(
            f"{len(truncated)} topic searches kept only the top {thresholds['top']} by stars: "
            + ", ".join(sorted(truncated))
        )

    return {
        "generated": args.today.isoformat(),
        "repository": {"github_id": own_id, "description": own.get("description"), "topics": own_topics},
        "settings": {**thresholds, "active_since": cutoff.isoformat(), "stoplist": config["stoplist"]},
        "categories": categories,
        "labels": labels,
        "listed": listed,
        "issues": issues,
        "gap_topics": [{"topic": t, "sources": s} for t, s in gap_topics.items()],
        "searches": search_summary,
        "candidates": ordered,
        "warnings": warnings,
        "stats": {
            "gh_requests": github.requests,
            "cache_hits": github.cache_hits,
            "candidates": len(ordered),
            "unlisted_candidates": sum(1 for c in ordered if not c["listed"]),
        },
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--today", type=date.fromisoformat, default=datetime.now(timezone.utc).date())
    parser.add_argument("--issue", type=int, action="append", help="explore only this issue; repeatable")
    parser.add_argument("--no-gaps", action="store_true", help="skip the gap search for existing categories")
    parser.add_argument("--top", type=int, help="repositories kept per topic search")
    parser.add_argument("--min-stars", type=int, help="override the star threshold")
    parser.add_argument("--refresh", action="store_true", help="ignore the cache")
    parser.add_argument("--cache-days", type=float, default=1.0, help="how long cached answers stay valid")
    parser.add_argument("--out", type=Path, help="default .reports/identity-explorer/<today>.json")
    parser.add_argument("--projects", type=Path, default=Path("projects.yaml"))
    parser.add_argument("--config", type=Path, default=Path("config/identity-explorer.yaml"))
    parser.add_argument("--reports", type=Path, default=Path(".reports"))
    args = parser.parse_args()

    github = GitHub(args.reports / "cache" / "identity-explorer", args.cache_days * 86400, args.refresh)
    try:
        result = explore(args, github)
    except ExplorerError as error:
        print(error, file=sys.stderr)
        return 1

    out = args.out or args.reports / "identity-explorer" / f"{args.today.isoformat()}.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(result, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")

    stats = result["stats"]
    print(f"{out.as_posix()}: {stats['candidates']} candidates, {stats['unlisted_candidates']} not listed, "
          f"{len(result['searches'])} topic searches, {stats['gh_requests']} gh requests, "
          f"{stats['cache_hits']} cache hits")
    for issue in result["issues"]:
        seeds = [s for s in issue["seeds"] if s["found"]]
        found = sum(1 for c in result["candidates"] if any(f.get("issue") == issue["number"] for f in c["found_by"]))
        print(f"  #{issue['number']} {issue['title']}: {len(seeds)} seeds "
              f"({sum(1 for s in seeds if s['listed'])} listed), {len(issue['topics'])} topics, "
              f"{found} candidates, {len(issue['unparsed'])} unparsed links")
    if result["gap_topics"]:
        found = sum(1 for c in result["candidates"] if any("gap" in f for f in c["found_by"]))
        print(f"  gaps: {len(result['gap_topics'])} topics, {found} candidates")
    for warning in result["warnings"]:
        print(f"warning: {warning}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
