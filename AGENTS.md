# AGENTS.md

Instructions for agents working in this repository live under `.agents/`.

- `.agents/rules-of-engagement.md`: how to answer, when to push back and ask, and which commands
  to run. Read it at the start of every session and follow it throughout.
- `.agents/skills/`: the skills, one folder per task. Load the matching skill before the task.
- `.agents/plans/`: the plans, active ones in the folder and closed ones in `archived/`. Read a
  plan only when the user asks for it.
- `Justfile`: every project command. Run `just --list` to see them.

## Tool-specific settings

Shared instructions and skills live in this file and in `.agents/`. A setting that no shared file
can express goes into the committed file of each tool that supports it, `.claude/settings.json`
for Claude Code and `.codex/config.toml` for Codex, and a change to one is mirrored in the other.
Access to sibling repositories is such a setting.

The GitHub MCP server is another. Claude Code reads it from `.mcp.json`, approved in
`.claude/settings.json`, and Codex from `[mcp_servers.github]` in `.codex/config.toml`. Both use
GitHub's remote server with the `repos`, `issues`, `pull_requests` and `actions` toolsets, and read
the token from the `GITHUB_PERSONAL_ACCESS_TOKEN` environment variable, which is never committed.
Without the token, use `gh`.

Claude Code reads skills only from `.claude/skills/`, so two relative links give it the shared files
without a second copy: `CLAUDE.md -> AGENTS.md` and `.claude/skills -> ../.agents/skills`.
`just agents-check` confirms both links and the skill frontmatter.
