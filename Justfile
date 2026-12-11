# Project commands. Run `just --list` to see them.

# LIST
##############################################################################

# Check projects.yaml for misspelled keys, duplicates and undeclared categories or labels
projects-check:
    python3 scripts/projects_check.py

# List the dead (💀) projects from the newest history snapshot; --apply removes them, --help lists options
dead-projects *args:
    python3 scripts/dead_projects.py {{args}}

# Collect topics and candidate projects for the open category issues into .reports/; --help lists options
identity-explorer *args:
    python3 scripts/identity_explorer.py {{args}}

# AGENTS
##############################################################################

# Check the agent links and the skill frontmatter with a local python3
agents-check:
    python3 scripts/agents_check.py
