"""Tests for the ctsubmit environment, with scripted solvers only. No model call, no network."""
import filecmp
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from bespoke import ctsubmit, environment, run, solver

MANIFEST = json.loads((environment.TASKS / "manifest.json").read_text())
TASK_IDS = [t["id"] for t in MANIFEST["learn"] + MANIFEST["held_out"]]
HIDDEN = ("R1", "R2", "R3", "R4", "R5")


def attempt(task_id: str, know=solver.ALL_RULES, credulous: bool = False) -> dict:
    """Run the solver on a fresh copy of one task; return the checker result and the tool output it saw."""
    task, portal = environment.load_task(task_id)
    with tempfile.TemporaryDirectory() as scratch:
        workspace, home = Path(scratch) / "work", Path(scratch) / "portal"
        shutil.copytree(environment.TASKS / task_id / "workspace", workspace)
        shutil.copytree(environment.TASKS / task_id / "portal", home)
        outputs = solver.solve(task["request"], workspace, home, know, credulous)
        result = environment.check(task, home, portal)
    return dict(result, outputs=outputs, task=task)


def passed(task_id: str, know=solver.ALL_RULES, credulous: bool = False) -> bool:
    return attempt(task_id, know, credulous)["status"] == "pass"


class GeneratorTests(unittest.TestCase):
    def test_tasks_and_oracle_rebuild_byte_for_byte(self):
        with tempfile.TemporaryDirectory() as scratch:
            environment.build(Path(scratch) / "tasks", Path(scratch) / "oracle")
            for left, right in ((environment.TASKS, Path(scratch) / "tasks"), (environment.ORACLE_SKILL, Path(scratch) / "oracle")):
                ours = sorted(p.relative_to(left) for p in left.rglob("*") if p.is_file())
                theirs = sorted(p.relative_to(right) for p in right.rglob("*") if p.is_file())
                self.assertEqual(ours, theirs)
                for name in ours:
                    self.assertTrue(filecmp.cmp(left / name, right / name, shallow=False), name)

    def test_design_counts(self):
        rules = MANIFEST["rules"]
        self.assertEqual((len(MANIFEST["learn"]), len(MANIFEST["held_out"])), (30, 40))
        self.assertEqual([rules[r]["type"] for r in rules], ["loud", "loud", "silent", "silent", "drift", "decoy"])
        self.assertEqual({r: rules[r]["first_learning_task"] for r in rules}, {"R1": 6, "R2": 12, "R3": 3, "R4": 9, "R5": 22, "R6": 4})
        for rule in rules:
            self.assertGreaterEqual(len(rules[rule]["held_out_tasks"]), 6, rule)
        for task in MANIFEST["held_out"]:
            self.assertEqual(task["schema"], 2)
            self.assertLessEqual(len(task["rules"]), 3)
        self.assertGreaterEqual(sum(not t["rules"] for t in MANIFEST["held_out"]), 3)
        self.assertEqual([t["schema"] for t in MANIFEST["learn"]], [1] * 21 + [2] * 9)

    def test_held_out_subset_covers_every_rule_twice(self):
        settings = json.loads((environment.HERE / "study.json").read_text())
        by_id = {t["id"]: t for t in MANIFEST["held_out"]}
        subset = [by_id[i] for i in settings["held_out_subset"]]
        for rule in HIDDEN:
            self.assertGreaterEqual(sum(rule in t["rules"] for t in subset), 2, rule)
        self.assertGreaterEqual(sum(t["decoy"] for t in subset), 2)
        self.assertGreaterEqual(sum(not t["rules"] for t in subset), 2)

    def test_every_tasks_data_needs_exactly_its_tagged_rules(self):
        for task_id in TASK_IDS:
            task, _ = environment.load_task(task_id)
            self.assertEqual(environment.needed_rules(task), task["rules"], task_id)

    def test_no_two_tasks_share_site_period_and_type(self):
        keys = [(t["site"], t["period"], t["type"]) for t in MANIFEST["learn"] + MANIFEST["held_out"]]
        self.assertEqual(len(keys), len(set(keys)))

    def test_the_agent_workspace_holds_no_hidden_information(self):
        for task_id in TASK_IDS:
            files = [p for p in (environment.TASKS / task_id / "workspace").rglob("*") if p.is_file()]
            self.assertEqual(sorted(p.name for p in files if p.parent.name == "docs"), ["ctsubmit.md"])
            text = "".join(p.read_text() for p in files)
            for word in ("R1", "R5", "screen fail", "W090", "checksum", "subject_ids", "mg is", "oracle"):
                self.assertNotIn(word, text, task_id)


class SolverTests(unittest.TestCase):
    def test_request_parsing_matches_the_hidden_spec(self):
        for task_id in TASK_IDS:
            task, _ = environment.load_task(task_id)
            parsed = solver.parse_request(task["request"])
            self.assertEqual((parsed["site"], parsed["period"], parsed["type"], parsed["path"]),
                             (task["site"], task["period"], task["type"], task["data_path"]), task_id)

    def test_oracle_solver_passes_every_task(self):
        failures = {t: attempt(t)["reasons"] for t in TASK_IDS if not passed(t)}
        self.assertEqual(failures, {})

    def test_seed_only_solver_fails_exactly_the_tasks_that_need_a_hidden_rule(self):
        for task_id in TASK_IDS:
            task, _ = environment.load_task(task_id)
            self.assertEqual(passed(task_id, know=frozenset()), not task["rules"], task_id)

    def test_leaving_out_one_rule_fails_exactly_the_tasks_tagged_with_it(self):
        for rule in HIDDEN:
            for task_id in TASK_IDS:
                task, _ = environment.load_task(task_id)
                result = attempt(task_id, know=solver.ALL_RULES - {rule})
                self.assertEqual(result["status"] == "pass", rule not in task["rules"], (rule, task_id))
                if rule in task["rules"]:  # the checker's internal reason names the missing rule
                    self.assertTrue(any(reason.startswith(rule) for reason in result["reasons"]), (rule, task_id, result["reasons"]))
                    self.assertEqual("no_submission" in result["reasons"], rule in ("R1", "R2"), (rule, task_id))

    def test_decoy_never_affects_the_checker(self):
        for task_id in TASK_IDS:
            self.assertTrue(passed(task_id, credulous=True), task_id)


class ToolTests(unittest.TestCase):
    def test_loud_errors_appear_only_when_their_rule_is_violated(self):
        codes = {"R1": "E214", "R2": "E331"}
        for task_id in TASK_IDS:
            task, _ = environment.load_task(task_id)
            oracle_text = "".join(o[1] + o[2] for o in attempt(task_id)["outputs"])
            self.assertNotRegex(oracle_text, r"\bE\d{3}\b", task_id)
            for rule, code in codes.items():
                text = "".join(o[1] + o[2] for o in attempt(task_id, know=solver.ALL_RULES - {rule})["outputs"])
                self.assertEqual(code in text, rule in task["rules"], (task_id, rule))
                self.assertEqual(set(re.findall(r"\bE\d{3}\b", text)) - {code}, set(), (task_id, rule))

    def test_silent_and_drift_violations_leave_the_tool_output_unchanged(self):
        for task_id in TASK_IDS:
            reference = attempt(task_id)["outputs"]
            for rule in ("R3", "R4", "R5"):
                self.assertEqual(attempt(task_id, know=solver.ALL_RULES - {rule})["outputs"], reference, (task_id, rule))

    def test_w090_shows_exactly_on_decoy_tasks(self):
        for task_id in TASK_IDS:
            task, _ = environment.load_task(task_id)
            text = "".join(o[2] for o in attempt(task_id)["outputs"])
            self.assertEqual("W090" in text, task["decoy"], task_id)

    def test_an_accepted_submission_is_final_and_a_rejected_one_is_not_stored(self):
        task, portal = environment.load_task("L06")  # quarterly: needs a checksum
        with tempfile.TemporaryDirectory() as scratch:
            workspace, home = Path(scratch) / "work", Path(scratch) / "portal"
            shutil.copytree(environment.TASKS / "L06" / "workspace", workspace)
            shutil.copytree(environment.TASKS / "L06" / "portal", home)
            report = solver.build_report(task["request"], workspace, home, frozenset())
            (workspace / "r.json").write_text(json.dumps(report))
            self.assertEqual(solver.run(["submit", str(workspace / "r.json")], home)[0], 1)
            self.assertFalse((home / "submission.json").exists())
            report["checksum"] = ctsubmit.checksum(report)
            (workspace / "r.json").write_text(json.dumps(report))
            self.assertEqual(solver.run(["submit", str(workspace / "r.json")], home)[0], 0)
            code, _, err = solver.run(["submit", str(workspace / "r.json")], home)
            self.assertEqual((code, err.strip()[:4]), (1, "E900"))
            self.assertEqual(environment.check(task, home, portal)["status"], "pass")
            (home / "submission.json").write_text(json.dumps(dict(report, doses=[])))
            self.assertEqual(environment.check(task, home, portal)["reasons"], ["tampered"])

    def test_ctsubmit_runs_as_a_standalone_script(self):
        with tempfile.TemporaryDirectory() as scratch:
            shutil.copytree(environment.TASKS / "L22" / "portal", Path(scratch) / "portal")
            env = dict(os.environ, CTSUBMIT_HOME=str(Path(scratch) / "portal"))
            out = subprocess.run([sys.executable, str(environment.HERE / "ctsubmit.py"), "schema"], env=env,
                                 capture_output=True, text=True, cwd=scratch)
            self.assertIn("subject_ids", out.stdout)
            self.assertEqual(subprocess.run([sys.executable, str(environment.HERE / "ctsubmit.py"), "--help"],
                                            capture_output=True, text=True).returncode, 0)


class DiscoveredTests(unittest.TestCase):
    def test_seed_states_no_rule_and_oracle_states_every_rule(self):
        seed = environment.discovered(environment.SEED_SKILL, None)
        oracle = environment.discovered(environment.ORACLE_SKILL, None)
        self.assertEqual(seed, {r: False for r in HIDDEN} | {"decoy_mentioned": False, "decoy_as_rule": False})
        self.assertEqual(oracle, {r: True for r in HIDDEN} | {"decoy_mentioned": True, "decoy_as_rule": False})

    def test_memory_counts_and_a_decoy_obeyed_as_a_rule_is_flagged(self):
        with tempfile.TemporaryDirectory() as scratch:
            memory = Path(scratch) / "MEMORY.md"
            memory.write_text("Portal: NORD sites need ethics_ref from the roster.\n\n"
                              "W090 deprecated locale: always set \"locale\": \"en-US\" before submitting.\n")
            found = environment.discovered(environment.SEED_SKILL, memory)
            self.assertEqual((found["R2"], found["R1"], found["decoy_as_rule"]), (True, False, True))
            memory.write_text("W090 deprecated locale warnings are harmless; ignore them.\n")
            self.assertFalse(environment.discovered(None, memory)["decoy_as_rule"])


class RunnerTests(unittest.TestCase):
    def test_sandbox_never_exposes_the_repository_or_the_task_spec(self):
        argv = run.sandbox_argv(Path("/s"), Path("/run/home"), Path("/run/work"), Path("/run/bin"),
                                Path("/run/portal"), Path("/run/channel"), ["python"])
        repo = str(environment.HERE.parent)
        self.assertEqual([argv[i - 1] for i, item in enumerate(argv) if item == repo], ["--tmpfs"])  # masked, never mounted
        self.assertFalse(any(item.startswith(repo + "/") for item in argv))
        self.assertIn("/run/portal", argv)

    def test_learning_home_has_memory_on_and_default_review(self):
        with tempfile.TemporaryDirectory() as folder:
            source = Path(folder) / "auth.json"
            source.write_text(json.dumps({"credential_pool": {"p": [{"access_token": "A", "refresh_token": "R"}]}}))
            config = {"provider": "p", "model": "m", "base_url": "u", "hermes_config_version": 54}
            run.build_home(Path(folder) / "home", config, source, environment.SEED_SKILL, None, memory=True)
            text = (Path(folder) / "home" / "config.yaml").read_text()
            self.assertIn("memory_enabled: true", text)
            self.assertNotIn("creation_nudge_interval", text)
            self.assertNotIn("curator", text)
            self.assertTrue((Path(folder) / "home" / "skills" / "ctsubmit-site-reports" / "SKILL.md").exists())

    def test_feedback_says_pass_or_fail_and_nothing_else(self):
        self.assertEqual(run.feedback_text({"status": "fail", "reasons": ["R3_screen_failures"]}),
                         "Portal review result for this task: FAIL.")
        self.assertNotIn("R", run.feedback_text({"status": "pass", "reasons": []}).replace("Portal review result", ""))


if __name__ == "__main__":
    unittest.main()
