# Project commands. Run `just --list` to see them.

# LIST
##############################################################################

# Check projects.yaml for misspelled keys, duplicates and undeclared categories or labels
projects-check:
    python3 scripts/projects_check.py

# AGENTS
##############################################################################

# Check the agent links and the skill frontmatter with a local python3
agents-check:
    python3 scripts/agents_check.py
