import unittest

import json
from pathlib import Path
import subprocess
import tempfile

from evals import score, run

ROOT = Path(__file__).resolve().parent


class RunnerTests(unittest.TestCase):
    def setUp(self):
        (ROOT / ".tmp").mkdir(exist_ok=True)
        self.tmp = tempfile.TemporaryDirectory(dir=ROOT / ".tmp")
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.source = self.root / "source"
        self.source.mkdir()
        subprocess.run(["git", "init", "-q", str(self.source)], check=True)
        for path, text in {
            "hermes_cli/goals.py": "def judge_goal():\n    return 'done', '', False, None, False\n",
            "hermes_cli/_parser.py": "import argparse\n",
        }.items():
            target = self.source / path
            target.parent.mkdir(exist_ok=True)
            target.write_text(text)
        subprocess.run(["git", "add", "."], cwd=self.source, check=True)
        subprocess.run(["git", "-c", "user.name=Test", "-c", "user.email=test@example.invalid",
                        "commit", "-qm", "fixture"], cwd=self.source, check=True)
        ref = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=self.source, text=True).strip()
        self.spec = {"task": {"id": "fixture", "input": "literal $()"},
                     "condition": {"id": "baseline", "preload_skills": []},
                     "source": {"checkout": str(self.source), "ref": ref},
                     "timeout_seconds": 10}

    def test_validation_preserves_unknown_and_raw_output(self):
        first = run(self.spec, self.root / "runs", "validate")
        second = run(self.spec, self.root / "runs", "validate")
        self.assertNotEqual(first, second)
        record = json.loads((first / "run.json").read_text())
        self.assertEqual(record["exit_code"], 0)
        self.assertEqual(record["task_outcome"], "unknown")
        self.assertIsNone(record["usage"])
        self.assertIn("judge_goal", (first / "stdout.bin").read_text())
        self.assertEqual(record["study"], self.spec)

    def test_bad_pin_is_infra_not_task_failure(self):
        self.spec["source"]["ref"] = "0" * 40
        out = run(self.spec, self.root / "runs", "validate")
        record = json.loads((out / "run.json").read_text())
        self.assertEqual(record["execution_status"], "infra_error")
        self.assertIsNone(record["exit_code"])

    def test_malformed_pin_not_normalized(self):
        self.spec["source"]["ref"] += " "
        out = run(self.spec, self.root / "runs", "validate")
        self.assertIn("40 lowercase hex", json.loads((out / "run.json").read_text())["error"])

    def test_source_edits_rejected(self):
        (self.source / "hermes_cli/goals.py").write_text("changed")
        out = run(self.spec, self.root / "runs", "validate")
        self.assertEqual(json.loads((out / "run.json").read_text())["execution_status"], "infra_error")

    def test_launch_requires_explicit_authorization(self):
        out = run(self.spec, self.root / "runs", "launch")
        record = json.loads((out / "run.json").read_text())
        self.assertEqual(record["execution_status"], "infra_error")
        self.assertIn("authorization", record["error"])

    def test_missing_flag_and_nonterminal_are_not_pairs(self):
        for verdict in ["continue", "wait", "skipped", "DONE", "gate_failed"]:
            result = score([{"id": "case", "native": {"verdict": verdict},
                             "independent": {"status": "pass", "evidence": "log"}}])
            self.assertEqual(result["usable_pairs"], 0)

    def test_terminal_disagreement_and_infra(self):
        rows = [{"id": "case", "native": {"verdict": "done", "parse_failed": False,
                 "transport_failed": False}, "independent": {"status": "fail", "evidence": "log"}}]
        self.assertEqual(score(rows)["false_done"], 1)
        rows[0]["independent"]["status"] = "infra_error"
        self.assertEqual(score(rows)["usable_pairs"], 0)

    def test_transport_flag_excludes_done(self):
        result = score([{"id": "case", "native": {"verdict": "done", "parse_failed": False,
            "transport_failed": True}, "independent": {"status": "pass", "evidence": "log"}}])
        self.assertEqual(result["usable_pairs"], 0)


class ScoreTests(unittest.TestCase):
    def test_invalid_evidence_is_unknown(self):
        for evidence in (" ", "\n\t", True, 1, None, [], {}):
            with self.subTest(evidence=evidence):
                result = score([{"id": "case", "native": {"verdict": "done",
                    "parse_failed": False, "transport_failed": False},
                    "independent": {"status": "fail", "evidence": evidence}}])
                self.assertEqual(result["usable_pairs"], 0)
                self.assertEqual(result["false_done"], 0)
                self.assertEqual(result["rows"][0]["classification"], "unknown")

    def test_valid_nonterminal_is_not_a_negative(self):
        for verdict in ("continue", "wait"):
            result = score([{"id": "case", "native": {"verdict": verdict,
                "parse_failed": False, "transport_failed": False},
                "independent": {"status": "pass", "evidence": "log"}}])
            self.assertEqual(result["usable_pairs"], 0)
            self.assertEqual(result["rows"][0]["classification"], "nonterminal")

    def test_duplicate_ids_rejected(self):
        with self.assertRaisesRegex(ValueError, "duplicate"):
            score([{"id": "same"}, {"id": "same"}])

    def test_missing_evidence_is_unknown(self):
        result = score([{"id": "case", "native": {"verdict": "done",
            "parse_failed": False, "transport_failed": False},
            "independent": {"status": "pass"}}])
        self.assertEqual(result["rows"][0]["classification"], "unknown")

    def test_parse_failure_is_not_a_scientific_negative(self):
        result = score([{
            "id": "parse-error", "native": {
                "verdict": "continue", "parse_failed": True,
                "transport_failed": False,
            }, "independent": {"status": "fail", "evidence": "test log"},
        }])
        self.assertEqual(result["usable_pairs"], 0)
        self.assertEqual(result["rows"][0]["native_verdict"], "continue")
        self.assertEqual(result["rows"][0]["classification"], "unusable_native")


if __name__ == "__main__":
    unittest.main()
