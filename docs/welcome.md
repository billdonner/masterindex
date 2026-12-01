# welcome: the screen a Claude Code session opens with

`welcome` (`tools/welcome.py`, symlinked at `~/bin/welcome`) prints one screen with
three parts. Claude Code shows it at the start of every session through a
`SessionStart` hook in `~/.claude/settings.json` (`~/bin/welcome --hook`, on
`startup` and `resume`). The user sees it; it is not added to Claude's context.

```
welcome                 the screen for the current folder
welcome --cwd ~/qross   the screen for another folder
welcome --hook          the hook form: reads the hook's JSON on stdin, answers with a systemMessage
```

| Part | Source |
|---|---|
| This project | The entity whose `repo` holds the folder: status, release (first sentence) and links from `current/index.json`; focus and note from `current/project-comments.json`; active tasks from `tasks/index.json`; active handoffs from `current/handoffs/index.json`; open sessions from `current/sessions.json`; branch and uncommitted or unpushed work from Git; version and build from `project.yml`; the repository's own skills from `.claude/skills` |
| Across the portfolio | The projects with focus `now`, then every other `now` or `maint` repository with work not committed or not pushed (at most 8; local Git only, no fetch) |
| General | `tools/welcome.md`, plain text. `{{SKILLS}}` becomes the skills in `~/.claude/skills` |

A folder outside every indexed repository gets a short "not in the portfolio index"
part instead of the first one. To change the general text, edit `tools/welcome.md`.

Tests: `python3 tools/test_welcome.py`.
