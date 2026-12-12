@AGENTS.md

## Claude Code notes

- Project permissions live in `.claude/settings.json`: secrets are unreadable, `git commit`/`git push`
  are denied, and starting the live bot asks for confirmation. Personal overrides go in
  `.claude/settings.local.json` (git-ignored).
- Put throwaway analysis scripts in your scratchpad or `scratch/`, never the repo root.
