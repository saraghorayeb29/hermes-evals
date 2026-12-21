"""Tests for the study logic. No model call, no network, no benchmark data."""
import json
import tempfile
import unittest
from pathlib import Path

import analysis
import study
import tasks


def control_rows(n_cell: int, n_sheet: int) -> list[dict]:
    rows = [{"id": f"c{i}", "instruction_type": "Cell-Level Manipulation", "eligible": True} for i in range(n_cell)]
    rows += [{"id": f"s{i}", "instruction_type": "Sheet-Level Manipulation", "eligible": True} for i in range(n_sheet)]
    return rows + [{"id": "broken", "instruction_type": "Cell-Level Manipulation", "eligible": False}]


class SplitTests(unittest.TestCase):
    def test_split_is_disjoint_seeded_and_skips_ineligible_tasks(self):
        rows = control_rows(60, 30)
        first, second = tasks.split(rows, 7, 30, 30), tasks.split(rows, 7, 30, 30)
        self.assertEqual(first, second)
        self.assertEqual(set(first["learn"]) & set(first["held_out"]), set())
        self.assertNotIn("broken", first["learn"] + first["held_out"])
        self.assertNotEqual(first["learn"], tasks.split(rows, 8, 30, 30)["learn"])

    def test_split_keeps_the_share_of_each_instruction_type(self):
        result = tasks.split(control_rows(60, 30), 7, 30, 30)
        for part in ("learn", "held_out"):
            self.assertEqual(sum(task.startswith("s") for task in result[part]), 10)

    def test_answer_position_takes_the_sheet_from_the_record(self):
        self.assertEqual(tasks.answer_position({"answer_position": "A1:B2", "answer_sheet": "LISTS"}), "'LISTS'!A1:B2")
        self.assertEqual(tasks.answer_position({"answer_position": "'X'!A1,B2", "answer_sheet": "Y"}), "'X'!A1,'Y'!B2")
        self.assertEqual(tasks.answer_position({"answer_position": "A1"}), "A1")


class OutcomeTests(unittest.TestCase):
    turn = {"usage": {"failed": False}}

    def test_only_a_graded_agent_run_is_a_pass_or_a_fail(self):
        self.assertEqual(study.classify(self.turn, 0, {"status": "fail", "detail": "no output file"})[0], "fail")
        self.assertEqual(study.classify(self.turn, 0, {"status": "pass", "detail": ""})[0], "pass")

    def test_timeout_crash_and_model_failure_are_infrastructure_errors(self):
        self.assertEqual(study.classify(None, None, None)[0], "infra_error")
        self.assertEqual(study.classify(None, 1, None)[0], "infra_error")
        self.assertEqual(study.classify({"usage": {"failed": True}}, 0, {"status": "fail", "detail": ""})[0], "infra_error")
        self.assertEqual(study.classify(self.turn, 0, {"status": "infra_error", "detail": "x"})[0], "infra_error")

    def test_a_run_whose_terminal_lacked_a_task_library_is_an_infrastructure_error(self):
        with tempfile.TemporaryDirectory() as folder:
            trace = Path(folder) / "trace.json"
            trace.write_text(json.dumps([{"role": "tool", "content": "ModuleNotFoundError: No module named 'openpyxl'"}]))
            self.assertEqual(study.missing_library(trace), "openpyxl")
            trace.write_text(json.dumps([{"role": "tool", "content": "ok"}]))
            self.assertIsNone(study.missing_library(trace))
        self.assertEqual(study.classify(self.turn, 0, {"status": "pass", "detail": ""}, "openpyxl")[0], "infra_error")

    def test_schedule_holds_every_run_once_in_a_seeded_order(self):
        runs = study.schedule(["a", "b"], ["t1", "t2", "t3"], 2, 1)
        self.assertEqual(len(runs), 12)
        self.assertEqual(len(set(runs)), 12)
        self.assertEqual(runs, study.schedule(["a", "b"], ["t1", "t2", "t3"], 2, 1))

    def test_review_usage_reads_the_hermes_log_line(self):
        with tempfile.TemporaryDirectory() as folder:
            log = Path(folder) / "agent.log"
            log.write_text("x\nINFO Background review complete: thread=bg-review calls=6 in=5219 out=1769 cache_read=75264 result=skill\n")
            self.assertEqual(study.review_usage(log), {"api_calls": 6, "input_tokens": 5219, "output_tokens": 1769,
                                                        "cache_read_tokens": 75264, "result": "skill"})
            log.write_text("no review here\n")
            self.assertIsNone(study.review_usage(log))

    def test_fresh_home_never_holds_a_refresh_token(self):
        with tempfile.TemporaryDirectory() as folder:
            source = Path(folder) / "auth.json"
            source.write_text(json.dumps({"credential_pool": {"p": [
                {"access_token": "A", "refresh_token": "R", "last_refresh": "2026-01-01"}]}}))
            config = {"provider": "p", "model": "m", "base_url": "u", "hermes_config_version": 54}
            study.build_home(Path(folder) / "home", config, source, None, 1)
            entry = json.loads((Path(folder) / "home" / "auth.json").read_text())["credential_pool"]["p"][0]
            self.assertEqual((entry["access_token"], entry["refresh_token"]), ("A", ""))
            self.assertNotIn("R", (Path(folder) / "home" / "auth.json").read_text().replace("2026", ""))


def run(arm, task, repeat, passed, tokens=100):
    return {"arm": arm, "task": task, "repeat": repeat, "passed": passed, "tokens": tokens,
            "instruction_type": "x", "tool_calls": 1, "loaded_skill": False}


class StatisticsTests(unittest.TestCase):
    def test_pass_rate_weights_each_task_once(self):
        rows = [run("a", "t1", "rep1", True), run("a", "t1", "rep2", False), run("a", "t2", "rep1", True)]
        self.assertAlmostEqual(analysis.arm_summary(rows, "a")["pass_rate"], 0.75)

    def test_paired_difference_uses_shared_tasks_only(self):
        rows = [run("a", "t1", "rep1", True), run("b", "t1", "rep1", False),
                run("a", "t2", "rep1", False), run("b", "t2", "rep1", False),
                run("a", "t3", "rep1", True)]
        result = analysis.paired_difference(rows, "a", "b")
        self.assertEqual((result["tasks"], result["better"], result["worse"]), (2, 1, 0))
        self.assertAlmostEqual(result["difference"], 0.5)

    def test_equal_arms_give_a_zero_difference_and_a_zero_interval(self):
        rows = [run(arm, f"t{i}", "rep1", i % 2 == 0) for arm in ("a", "b") for i in range(10)]
        result = analysis.paired_difference(rows, "a", "b")
        self.assertEqual((result["difference"], result["low"], result["high"]), (0, 0, 0))

    def test_interval_covers_the_mean_and_is_seeded(self):
        values = [0.0] * 12 + [1.0] * 8
        low, high = analysis.bootstrap_interval(values)
        self.assertLess(low, 0.4)
        self.assertGreater(high, 0.4)
        self.assertEqual((low, high), analysis.bootstrap_interval(values))

    def test_retention_is_held_out_gain_minus_learning_gain(self):
        learn = [run("s", "l1", "rep1", True), run("n", "l1", "rep1", False)]
        held = [run("s", "h1", "rep1", False), run("n", "h1", "rep1", False)]
        result = analysis.retention(held, learn, "s", "n")
        self.assertEqual((result["gain_learn"], result["gain_held_out"], result["retention"]), (1, 0, -1))

    def test_repeat_disagreement_counts_tasks_with_mixed_outcomes(self):
        rows = [run("a", "t1", "rep1", True), run("a", "t1", "rep2", False),
                run("a", "t2", "rep1", True), run("a", "t2", "rep2", True), run("a", "t3", "rep1", True)]
        self.assertEqual(analysis.repeat_agreement(rows, "a"),
                         {"arm": "a", "tasks_with_two_repeats": 2, "tasks_where_repeats_disagree": 1})


    def test_stream_summary_counts_reviews_and_tokens(self):
        row = {"passed": True, "review_result": "skill", "in_task_skill_calls": ["skill_view"], "skills": ["s"],
               "patches": 2, "skill_bytes": 10, "task_tokens": 5, "review_tokens": 7}
        summary = analysis.stream_summary([row, dict(row, passed=False, review_result="none", in_task_skill_calls=[])])
        self.assertEqual((summary["passed"], summary["passed_first_half"], summary["passed_second_half"]), (1, 1, 0))
        self.assertEqual((summary["reviews_that_wrote_a_skill"], summary["tasks_where_the_agent_loaded_a_skill"]), (1, 1))
        self.assertEqual((summary["task_tokens"], summary["review_tokens"]), (10, 14))


    def test_same_tasks_pairs_improvement_against_the_first_skill(self):
        rows = []
        for task in ("a", "b", "c"):
            for arm, passed in (("no_skills", False), ("learned_1", task == "a"), ("learned_30", task != "c")):
                rows.append({"arm": arm, "task": task, "repeat": "rep1", "passed": passed, "tokens": 10,
                             "tool_calls": 1, "loaded_skill": arm != "no_skills"})
        stream = [{"task": "a", "passed": False}, {"task": "b", "passed": True}, {"task": "c", "passed": False}]
        result = analysis.same_tasks(rows, stream, "no_skills")
        pairs = {(d["arm"], d["baseline"]): round(d["difference"], 3) for d in result["differences"]}
        self.assertEqual(pairs[("learned_30", "learned_1")], round(1 / 3, 3))
        self.assertEqual(pairs[("learned_1", "no_skills")], round(1 / 3, 3))
        fixed = {row["arm"]: row["pass_rate"] for row in result["failed_while_learning"]}
        self.assertEqual((fixed["learned_30"], fixed["no_skills"]), (0.5, 0.0))


class CommittedRecordsTests(unittest.TestCase):
    def test_committed_runs_reproduce_the_committed_report(self):
        here = Path(__file__).resolve().parent
        committed = json.loads((here / "results" / "report.json").read_text())
        committed.pop("stored_answers")  # needs the benchmark's golden workbooks, which are not committed
        result = json.loads(json.dumps(analysis.report(here / "results" / "runs", baseline="no_skills")))
        self.assertEqual(result, committed)


if __name__ == "__main__":
    unittest.main()
