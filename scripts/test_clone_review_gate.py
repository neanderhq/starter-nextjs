"""Check the entry point of the inline required review workflow."""
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from textwrap import dedent
import unittest
from unittest.mock import patch


WORKFLOW = Path(__file__).resolve().parents[1] / ".github/workflows/clone-codex-review.yml"
DAYMARK = "neanderhq/daymark"
HEAD = "a" * 40
BASE = "b" * 40
SCHEDULER = "neanderhq/neander-meeting-booking"


class CloneReviewGateTests(unittest.TestCase):
    def run_gate(self, reported_count, commits, repository=DAYMARK, repo_id="1453485226",
                 base_id=1453485226, branch="codex/docs"):
        pr_path = f"repos/{repository}/pulls/12"
        step = dedent(WORKFLOW.read_text().split("        run: |\n", 1)[1])
        main_script = step.split("\n", 1)[1].rsplit("\nPY", 1)[0]
        program = main_script.rsplit("\ntry:\n    main()", 1)[0]
        verifier = {}
        exec(compile(program, str(WORKFLOW), "exec"), verifier)

        pull = {
            "number": 12,
            "state": "open",
            "commits": reported_count,
            "head": {"ref": branch, "sha": HEAD, "repo": {"full_name": repository, "id": base_id, "default_branch": "main"}},
            "base": {"ref": "main", "sha": BASE, "repo": {"full_name": repository, "id": base_id, "default_branch": "main"}},
        }
        head_commit = {"commit": {"message": "Update documentation"}}
        history = [{"commit": {"message": message}} for message in commits]
        responses = {
            f"repos/{repository}/commits/{HEAD}": head_commit,
            pr_path: pull,
        }
        for start in range(0, len(history), 100):
            responses[f"{pr_path}/commits?per_page=100&page={start // 100 + 1}"] = history[start:start + 100]
        if len(history) % 100 == 0:
            responses[f"{pr_path}/commits?per_page=100&page={len(history) // 100 + 1}"] = []
        responses[f"{pr_path}/reviews?per_page=100&page=1"] = []
        verifier["api"] = responses.__getitem__
        if branch != "codex/docs":
            from unittest.mock import Mock
            verifier["time"] = Mock(monotonic=Mock(side_effect=[0, 1, 2701]))

        with TemporaryDirectory() as directory:
            event = Path(directory) / "event.json"
            event.write_text(json.dumps({"pull_request": pull}))
            with patch.dict(os.environ, GITHUB_REPOSITORY=repository, GITHUB_REPOSITORY_ID=repo_id, GITHUB_EVENT_PATH=str(event)):
                verifier["main"]()

    def test_scheduler_aliases_preserve_history_and_signed_review(self):
        for repo in (DAYMARK, SCHEDULER):
            with self.subTest(repository=repo):
                self.run_gate(1, ["Docs"], repo)
                with self.assertRaisesRegex(SystemExit, "generated fix"):
                    self.run_gate(2, ["Apply a Daymark maintenance fix", "Docs"], repo)
                with self.assertRaisesRegex(SystemExit, "complete Daymark"):
                    self.run_gate(2, ["Docs"], repo)
                for prefix in ("daymark", "clone"):
                    with self.assertRaisesRegex(SystemExit, "signed Codex review"):
                        self.run_gate(1, ["Fix"], repo, branch=f"codex/{prefix}-fix-0123456789abcdef")

    def test_reused_or_mismatched_scheduler_identity_is_rejected(self):
        for repo in (DAYMARK, SCHEDULER):
            for env, base in (("7", 7), ("", None), ("7", 1453485226), ("1453485226", 7)):
                with self.subTest(repository=repo, env=env, base=base):
                    with self.assertRaisesRegex(ValueError, "Scheduler repository identity"):
                        self.run_gate(1, ["Docs"], repo, env, base)
        with self.assertRaisesRegex(ValueError, "Scheduler repository identity"):
            self.run_gate(1, ["Docs"], "neanderhq/unrelated")
        self.run_gate(1, ["Docs"], "neanderhq/unrelated", "7", 7)

    def test_complete_ordinary_history_passes(self):
        self.run_gate(250, ["Update documentation"] * 250)

    def test_truncated_history_cannot_pass(self):
        with self.assertRaisesRegex(SystemExit, "complete Daymark pull request history"):
            self.run_gate(251, ["Update documentation"] * 250)

    def test_generated_change_on_ordinary_branch_cannot_pass(self):
        with self.assertRaisesRegex(SystemExit, "generated fix"):
            self.run_gate(2, ["Apply a Daymark maintenance fix", "Update documentation"])


if __name__ == "__main__":
    unittest.main()
