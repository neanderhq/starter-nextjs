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
PR_PATH = f"repos/{DAYMARK}/pulls/12"


class CloneReviewGateTests(unittest.TestCase):
    def run_gate(self, reported_count, commits):
        step = dedent(WORKFLOW.read_text().split("        run: |\n", 1)[1])
        main_script = step.split("\n", 1)[1].rsplit("\nPY", 1)[0]
        program = main_script.rsplit("\ntry:\n    main()", 1)[0]
        verifier = {}
        exec(compile(program, str(WORKFLOW), "exec"), verifier)

        pull = {
            "number": 12,
            "state": "open",
            "commits": reported_count,
            "head": {"ref": "codex/docs", "sha": HEAD, "repo": {"full_name": DAYMARK}},
            "base": {"ref": "main", "sha": BASE, "repo": {"full_name": DAYMARK}},
        }
        head_commit = {"commit": {"message": "Update documentation"}}
        history = [{"commit": {"message": message}} for message in commits]
        responses = {
            f"repos/{DAYMARK}/commits/{HEAD}": head_commit,
            PR_PATH: pull,
        }
        for start in range(0, len(history), 100):
            responses[f"{PR_PATH}/commits?per_page=100&page={start // 100 + 1}"] = history[start:start + 100]
        if len(history) % 100 == 0:
            responses[f"{PR_PATH}/commits?per_page=100&page={len(history) // 100 + 1}"] = []
        verifier["api"] = responses.__getitem__

        with TemporaryDirectory() as directory:
            event = Path(directory) / "event.json"
            event.write_text(json.dumps({"pull_request": pull}))
            with patch.dict(os.environ, GITHUB_REPOSITORY=DAYMARK, GITHUB_EVENT_PATH=str(event)):
                verifier["main"]()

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
