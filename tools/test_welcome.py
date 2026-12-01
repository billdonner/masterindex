#!/usr/bin/env python3
"""Tests for welcome.py. Run: python3 tools/test_welcome.py"""
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import welcome  # noqa: E402


class WelcomeTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.base = Path(directory.name).resolve()
        self.root = self.base / "index"
        self.app = self.base / "app"
        self.other = self.base / "other"
        for repo in (self.app, self.other):
            repo.mkdir()
            subprocess.run(["git", "init", "-q", str(repo)], check=True)
        (self.app / "Sources").mkdir()
        (self.app / "project.yml").write_text('MARKETING_VERSION: "1.2"\nCURRENT_PROJECT_VERSION: 34\n')
        (self.other / "draft.txt").write_text("x")
        self.write("current/index.json", {"entities": [
            {"id": "app-id", "name": "App", "kind": "app", "status": "live", "repo": str(self.app),
             "release": "Version 1.2 is live. More detail follows.", "links": {"appStore": "https://example.com/app", "website": None}},
            {"id": "other-id", "name": "Other", "kind": "tool", "status": "active", "repo": str(self.other)},
            {"id": "remote-id", "name": "Remote", "kind": "app", "status": "active", "repo": "github:someone/remote"},
        ]})
        self.write("current/project-comments.json", {"comments": {
            "app-id": {"focus": "now", "text": "Ship it."}, "other-id": {"focus": "maint"}}})
        self.write("tasks/index.json", {"entryTasks": {"app-id": [{"name": "Link check", "status": "active"}]}})
        self.write("current/handoffs/index.json", {"directives": [
            {"id": "d1", "targets": ["app-id"], "status": "active", "summary": "Do the thing."},
            {"id": "d2", "targets": ["app-id"], "status": "done", "summary": "Old thing."}]})
        self.write("current/sessions.json", {"sessions": [{"entityId": "app-id", "name": "APP"}]})

    def write(self, name, data):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(data))

    def test_project_section_from_a_subfolder(self):
        text = welcome.screen(self.app / "Sources", self.root)
        self.assertIn("THIS PROJECT  App  (app-id)", text)
        self.assertIn("your focus: now", text)
        self.assertIn("Ship it.", text)
        self.assertIn("Version 1.2 is live.", text)
        self.assertNotIn("More detail", text)
        self.assertIn("1.2 (34) in project.yml", text)
        self.assertIn("1 open: APP", text)
        self.assertIn("Link check", text)
        self.assertIn("Do the thing.", text)
        self.assertNotIn("Old thing.", text)
        self.assertIn("App Store https://example.com/app", text)

    def test_other_repositories_with_work_waiting_are_listed(self):
        text = welcome.screen(self.app, self.root)
        self.assertIn("1 changed  (maint)", text)
        self.assertIn("Focus now: App", text)

    def test_current_project_is_not_repeated_under_attention(self):
        text = welcome.screen(self.other, self.root)
        self.assertNotIn("1 changed  (maint)", text)
        self.assertIn("1 changed  (now)", text)  # the app repo: project.yml is untracked

    def test_folder_outside_the_index(self):
        text = welcome.screen(self.base, self.root)
        self.assertIn("Not in the portfolio index.", text)

    def test_missing_index_still_shows_the_readme(self):
        text = welcome.screen(self.base, self.base / "nowhere")
        self.assertIn("TERMINAL TOOLS", text)
        self.assertNotIn("{{SKILLS}}", text)

    def test_hook_form_is_a_system_message(self):
        done = subprocess.run([sys.executable, welcome.__file__, "--hook"], input=json.dumps({"cwd": str(self.base)}),
                              capture_output=True, text=True, check=True)
        self.assertIn("TERMINAL TOOLS", json.loads(done.stdout)["systemMessage"])


if __name__ == "__main__":
    unittest.main()
