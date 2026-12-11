"""Check the agent links and the Agent Skills frontmatter in .agents/skills.

Standard library only, Python 3.9 or newer, so it runs on whatever python3 a machine has. It reads
the frontmatter subset that skills use: top-level `key: value` pairs, plain or quoted scalars,
folded (`>`) and literal (`|`) blocks, a `metadata` map of scalars, and lists of scalars. Anything
else is an error that names the line.
"""

from __future__ import annotations

import os
import re
import sys
from pathlib import Path

SPEC_KEYS = {"name", "description", "license", "compatibility", "metadata", "allowed-tools"}
SCOPE = re.compile(r"[a-z][a-z0-9-]*")
KEY = re.compile(r"^([A-Za-z][A-Za-z0-9_-]*):(?:\s+(.*))?$")
LINKS = (("CLAUDE.md", "AGENTS.md"), (".claude/skills", "../.agents/skills"))


class FrontmatterError(ValueError):
    pass


def scalar(raw: str, line: int) -> str:
    raw = raw.strip()
    if raw and raw[0] in "\"'":
        quote = raw[0]
        if len(raw) < 2 or raw[-1] != quote:
            raise FrontmatterError(f"line {line}: unterminated quoted value")
        inner = raw[1:-1]
        if quote == "'":
            return inner.replace("''", "'")
        return re.sub(r'\\(["\\nt])', lambda m: {"n": "\n", "t": "\t"}.get(m.group(1), m.group(1)), inner)
    if (raw and raw[0] in "{[&*!|>") or raw.startswith("- "):
        raise FrontmatterError(f"line {line}: unsupported YAML value {raw!r}")
    return re.sub(r"\s+#.*$", "", raw)


def block(lines: list[str], start: int, style: str) -> tuple[str, int]:
    body, index = [], start
    while index < len(lines) and (not lines[index].strip() or lines[index].startswith((" ", "\t"))):
        body.append(lines[index].strip())
        index += 1
    while body and not body[-1]:
        body.pop()
    end = "" if style.endswith("-") or not body else "\n"
    if style.startswith("|"):
        return "\n".join(body) + end, index
    text, paragraph = [], []
    for item in body:
        if item:
            paragraph.append(item)
        elif paragraph:
            text.append(" ".join(paragraph))
            paragraph = []
    if paragraph:
        text.append(" ".join(paragraph))
    return "\n".join(text) + end, index


def parse(text: str) -> dict:
    lines = text.splitlines()
    data: dict = {}
    index = 0
    while index < len(lines):
        line, number = lines[index], index + 2
        if not line.strip() or line.lstrip().startswith("#"):
            index += 1
            continue
        if line.startswith((" ", "\t")):
            raise FrontmatterError(f"line {number}: unexpected indentation")
        match = KEY.match(line)
        if not match:
            raise FrontmatterError(f"line {number}: expected `key: value`")
        key, raw = match.group(1), (match.group(2) or "").strip()
        index += 1
        if raw and raw[0] in "|>":
            data[key], index = block(lines, index, raw)
        elif raw:
            data[key] = scalar(raw, number)
        else:
            children = []
            while index < len(lines) and (not lines[index].strip() or lines[index].startswith((" ", "\t"))):
                if lines[index].strip():
                    children.append((lines[index].strip(), index + 2))
                index += 1
            if all(child.startswith("- ") for child, _ in children) and children:
                data[key] = [scalar(child[2:], n) for child, n in children]
            else:
                mapping = {}
                for child, n in children:
                    sub = KEY.match(child)
                    if not sub or not sub.group(2):
                        raise FrontmatterError(f"line {n}: expected `key: value` inside {key}")
                    mapping[sub.group(1)] = scalar(sub.group(2), n)
                data[key] = mapping
    return data


def check_links() -> list[str]:
    errors = []
    for link, target in LINKS:
        path = Path(link)
        if not path.is_symlink() or os.readlink(path) != target:
            errors.append(f"{link}: must be a symlink to {target}")
        elif not path.exists():
            errors.append(f"{link}: dangling symlink to {target}")
    return errors


def check_skill(folder: Path) -> list[str]:
    skill = folder / "SKILL.md"
    if not skill.is_file():
        return [f"{folder}: no SKILL.md"]
    text = skill.read_text(encoding="utf-8")
    parts = text.split("---\n", 2)
    if not text.startswith("---\n") or len(parts) < 3:
        return [f"{skill}: no frontmatter on the first line"]
    try:
        meta = parse(parts[1])
    except FrontmatterError as error:
        return [f"{skill}: frontmatter {error}"]
    errors = []
    if meta.get("name") != folder.name:
        errors.append(f"{skill}: name {meta.get('name')!r} differs from the folder {folder.name!r}")
    description = meta.get("description")
    if not isinstance(description, str) or not description.strip():
        errors.append(f"{skill}: description missing")
    elif len(description) > 1024:
        errors.append(f"{skill}: description has {len(description)} characters, limit 1024")
    extra = sorted(set(meta) - SPEC_KEYS)
    if extra:
        errors.append(f"{skill}: keys outside the Agent Skills spec: {', '.join(extra)}")
    metadata = meta.get("metadata", {})
    if not isinstance(metadata, dict):
        errors.append(f"{skill}: metadata must be a map")
    elif "scope" in metadata and not SCOPE.fullmatch(metadata["scope"]):
        errors.append(f"{skill}: metadata.scope must be common, local or a lowercase stack name such as python")
    return errors


def main() -> int:
    errors = check_links()
    skills = Path(".agents/skills")
    if not skills.is_dir():
        errors.append(".agents/skills: missing")
    else:
        for folder in sorted(p for p in skills.iterdir() if p.is_dir()):
            errors.extend(check_skill(folder))
    for error in errors:
        print(error, file=sys.stderr)
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
