#!/usr/bin/env python3
"""The screen Claude Code shows when a session opens: this project, what needs attention, the general readme.

    welcome            print the screen for the current folder
    welcome --hook     the SessionStart hook form: reads the hook's JSON on stdin and
                       answers with a "systemMessage", which the user sees and Claude does not

The general part is tools/welcome.md; the rest is read live from the index, the owner
ledger, the task and handoff registries, the open-session list and Git.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import textwrap
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
README = Path(__file__).resolve().parent / "welcome.md"
WIDTH = 76
ATTENTION_LIMIT = 8
LINK_LABELS = {"appStore": "App Store", "testFlight": "TestFlight", "website": "Website", "github": "GitHub"}


def read_json(path: Path) -> Any:
    try:
        return json.loads(path.read_text())
    except (OSError, ValueError):
        return {}


def local_repo(entity: dict) -> Path | None:
    repo = entity.get("repo")
    if not isinstance(repo, str) or not repo.startswith(("~", "/")):
        return None
    return Path(repo).expanduser()


def entities_at(entities: list[dict], cwd: Path) -> list[dict]:
    """The entities whose repository holds cwd; the deepest repository wins."""
    cwd = cwd.resolve()
    best: list[dict] = []
    depth = -1
    for entity in entities:
        repo = local_repo(entity)
        if repo is None:
            continue
        repo = repo.resolve()
        if cwd != repo and repo not in cwd.parents:
            continue
        if len(repo.parts) > depth:
            best, depth = [entity], len(repo.parts)
        elif len(repo.parts) == depth:
            best.append(entity)
    return best


def git_state(repo: Path) -> dict | None:
    """Branch, changed files and commits not pushed, from one local Git call (no fetch)."""
    try:
        done = subprocess.run(["git", "-C", str(repo), "status", "--porcelain", "-b"],
                              capture_output=True, text=True, timeout=3)
    except (OSError, subprocess.TimeoutExpired):
        return None
    if done.returncode:
        return None
    lines = done.stdout.splitlines()
    head = lines[0] if lines else ""
    ahead = re.search(r"ahead (\d+)", head)
    behind = re.search(r"behind (\d+)", head)
    return {"branch": head[3:].split("...")[0].strip(),
            "changed": len(lines) - 1,
            "ahead": int(ahead.group(1)) if ahead else 0,
            "behind": int(behind.group(1)) if behind else 0}


def describe_git(state: dict) -> str:
    parts = []
    if state["changed"]:
        parts.append(f"{state['changed']} changed")
    if state["ahead"]:
        parts.append(f"{state['ahead']} not pushed")
    if state["behind"]:
        parts.append(f"{state['behind']} behind")
    return ", ".join(parts) or "clean"


def build_number(repo: Path) -> str | None:
    try:
        text = (repo / "project.yml").read_text()
    except OSError:
        return None
    version = re.search(r"MARKETING_VERSION:\s*\"?([\w.]+)", text)
    build = re.search(r"CURRENT_PROJECT_VERSION:\s*\"?(\d+)", text)
    if not build:
        return None
    return f"{version.group(1)} ({build.group(1)})" if version else build.group(1)


def skills_in(folder: Path) -> list[str]:
    return sorted(p.parent.name for p in folder.glob("*/SKILL.md"))


def first_sentence(text: str, limit: int = 2 * WIDTH) -> str:
    text = " ".join(str(text or "").split())
    cut = re.search(r"(?<=\.)\s", text)
    if cut:
        text = text[:cut.start()]
    return text if len(text) <= limit else text[:limit - 1].rstrip() + "…"


def field(label: str, value: str) -> list[str]:
    indent = " " * 13
    return textwrap.wrap(value, WIDTH, initial_indent=f"  {label:<11}", subsequent_indent=indent,
                         break_long_words=False, break_on_hyphens=False)


def project_section(cwd: Path, index: dict, ledger: dict, tasks: dict, handoffs: dict, sessions: dict) -> list[str]:
    here = entities_at(index.get("entities", []), cwd)
    if not here:
        lines = [f"THIS FOLDER  {cwd}", "  Not in the portfolio index."]
        state = git_state(cwd)
        if state:
            lines.append(f"  Git        {state['branch']}: {describe_git(state)}")
        return lines

    entity = here[0]
    repo = local_repo(entity)
    note = ledger.get(entity["id"], {})
    lines = [f"THIS PROJECT  {entity.get('name', entity['id'])}  ({entity['id']})"]
    status = f"{entity.get('kind', '?')}, {entity.get('status', '?')}"
    if note.get("focus"):
        status += f"; your focus: {note['focus']}"
    lines += field("Status", status)
    if note.get("text"):
        lines += field("Your note", note["text"])
    if entity.get("release"):
        lines += field("Release", first_sentence(entity["release"]))
    version = build_number(repo)
    if version:
        lines += field("Build", f"{version} in project.yml")
    state = git_state(repo)
    if state:
        lines += field("Git", f"{state['branch']}: {describe_git(state)}")
    names = [s.get("name", "?") for s in sessions.get("sessions", []) if s.get("entityId") == entity["id"]]
    if names:
        lines += field("Sessions", f"{len(names)} open: " + ", ".join(names))
    recurring = [t.get("name", t.get("taskId", "?")) for t in tasks.get("entryTasks", {}).get(entity["id"], [])
                 if t.get("status") == "active"]
    if recurring:
        lines += field("Tasks", "; ".join(recurring))
    for directive in handoffs.get("directives", []):
        if directive.get("status") == "active" and set(directive.get("targets", [])) & {entity["id"], "all-entities"}:
            lines += field("Handoff", first_sentence(directive.get("summary", directive.get("id", ""))))
    links = [f"{label} {entity['links'][key]}" for key, label in LINK_LABELS.items()
             if (entity.get("links") or {}).get(key)]
    for link in links:
        lines += field("Link", link)
    own = skills_in(repo / ".claude" / "skills")
    if own:
        lines += field("Skills", "  ".join(f"/{name}" for name in own))
    if len(here) > 1:
        lines += field("Also here", ", ".join(e["id"] for e in here[1:]))
    return lines


def attention_section(cwd: Path, index: dict, ledger: dict) -> list[str]:
    """Projects you are focused on (now or maint) whose repository has work that is not committed or pushed."""
    current = {str(local_repo(e).resolve()) for e in entities_at(index.get("entities", []), cwd)}
    repos: dict[str, tuple[int, str]] = {}
    for entity in index.get("entities", []):
        focus = ledger.get(entity["id"], {}).get("focus")
        repo = local_repo(entity)
        if focus not in ("now", "maint") or repo is None or not (repo / ".git").exists():
            continue
        key = str(repo.resolve())
        rank = 0 if focus == "now" else 1
        if key not in current and (key not in repos or rank < repos[key][0]):
            repos[key] = (rank, focus)
    with ThreadPoolExecutor(max_workers=12) as pool:
        states = dict(zip(repos, pool.map(lambda path: git_state(Path(path)), repos)))
    waiting = sorted((repos[path][0], -(state["changed"] + state["ahead"]), path)
                     for path, state in states.items() if state and (state["changed"] or state["ahead"]))
    now = sorted(e.get("name", e["id"]) for e in index.get("entities", [])
                 if ledger.get(e["id"], {}).get("focus") == "now")
    lines = []
    if now:
        lines += textwrap.wrap("Focus now: " + ", ".join(now), WIDTH, initial_indent="  ", subsequent_indent="    ")
    home = str(Path.home())
    for _, _, path in waiting[:ATTENTION_LIMIT]:
        shown = "~" + path[len(home):] if path.startswith(home) else path
        lines.append(f"  {shown:<28} {describe_git(states[path])}  ({repos[path][1]})")
    if len(waiting) > ATTENTION_LIMIT:
        lines.append(f"  and {len(waiting) - ATTENTION_LIMIT} more: run project-monitor")
    if not waiting:
        lines.append("  Every other focused repository is committed and pushed.")
    return ["ACROSS THE PORTFOLIO  (work not committed or pushed)"] + lines


def readme_section() -> list[str]:
    try:
        text = README.read_text()
    except OSError:
        return []
    names = "  ".join(f"/{name}" for name in skills_in(Path.home() / ".claude" / "skills"))
    listing = "\n".join(textwrap.wrap(names, WIDTH, initial_indent="  ", subsequent_indent="  "))
    return text.replace("{{SKILLS}}", listing or "  (none)").rstrip().splitlines()


def screen(cwd: Path, root: Path = ROOT) -> str:
    index = read_json(root / "current" / "index.json")
    ledger = read_json(root / "current" / "project-comments.json").get("comments", {})
    tasks = read_json(root / "tasks" / "index.json")
    handoffs = read_json(root / "current" / "handoffs" / "index.json")
    sessions = read_json(root / "current" / "sessions.json")
    sections = [project_section(cwd, index, ledger, tasks, handoffs, sessions),
                attention_section(cwd, index, ledger),
                readme_section()]
    return "\n\n".join("\n".join(section) for section in sections if section)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--hook", action="store_true", help="Run as a Claude Code SessionStart hook.")
    parser.add_argument("--cwd", help="Show the screen for this folder instead of the current one.")
    args = parser.parse_args()
    cwd = args.cwd
    if args.hook and not cwd:
        try:
            cwd = json.load(sys.stdin).get("cwd")
        except ValueError:
            cwd = None
    text = screen(Path(cwd or os.getcwd()))
    if args.hook:
        print(json.dumps({"systemMessage": "\n" + text, "suppressOutput": True}))
    else:
        print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
