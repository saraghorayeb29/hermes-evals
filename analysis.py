"""Statistics and figures for the self-improvement study. Reads run.json files; makes no model call.

The unit of analysis is the task. Each arm's pass rate is the mean over tasks of the task's mean
over its repeats. Every comparison is paired on the task, and every interval resamples tasks.
"""
import argparse
import json
import random
from pathlib import Path

BOOTSTRAP_SAMPLES = 10000
SEED = 20261125


def load_runs(folder: Path) -> list[dict]:
    """Every usable run under an evaluate folder, as {arm, task, repeat, passed, tokens, ...}."""
    rows = []
    for path in sorted(folder.glob("*/*/rep*/run.json")):
        record = json.loads(path.read_text())
        if record["status"] not in ("pass", "fail"):
            continue
        turn = record["turn"]
        rows.append({"arm": path.parts[-4], "task": record["task"], "repeat": path.parts[-2],
                     "instruction_type": record["instruction_type"], "passed": record["status"] == "pass",
                     "tokens": turn["usage"]["total_tokens"], "tool_calls": turn["tool_calls"],
                     "loaded_skill": "skill_view" in turn["skill_tool_calls"]})
    return rows


def infra_counts(folder: Path) -> dict[str, int]:
    """Infrastructure errors per arm, counted over every attempt that is kept on disk."""
    counts: dict[str, int] = {}
    for path in folder.glob("*/*/rep*/run.json"):
        if json.loads(path.read_text())["status"] == "infra_error":
            counts[path.parts[-4]] = counts.get(path.parts[-4], 0) + 1
    return counts


def task_means(rows: list[dict], arm: str, field: str = "passed") -> dict[str, float]:
    """Mean of `field` over the repeats of each task, for one arm."""
    by_task: dict[str, list[float]] = {}
    for row in rows:
        if row["arm"] == arm:
            by_task.setdefault(row["task"], []).append(float(row[field]))
    return {task: sum(values) / len(values) for task, values in by_task.items()}


def mean(values: list[float]) -> float:
    return sum(values) / len(values)


def bootstrap_interval(values: list[float], seed: int = SEED) -> tuple[float, float]:
    """95% percentile interval of the mean, resampling the values (one value per task)."""
    rng = random.Random(seed)
    n = len(values)
    means = sorted(mean([values[rng.randrange(n)] for _ in range(n)]) for _ in range(BOOTSTRAP_SAMPLES))
    return means[int(0.025 * BOOTSTRAP_SAMPLES)], means[int(0.975 * BOOTSTRAP_SAMPLES) - 1]


def paired_difference(rows: list[dict], arm: str, baseline: str, field: str = "passed") -> dict:
    """Arm minus baseline on the tasks that both arms have, with a paired bootstrap over tasks."""
    a, b = task_means(rows, arm, field), task_means(rows, baseline, field)
    shared = sorted(set(a) & set(b))
    differences = [a[task] - b[task] for task in shared]
    low, high = bootstrap_interval(differences)
    return {"arm": arm, "baseline": baseline, "tasks": len(shared), "difference": mean(differences),
            "low": low, "high": high,
            "better": sum(d > 0 for d in differences), "worse": sum(d < 0 for d in differences)}


def arm_summary(rows: list[dict], arm: str) -> dict:
    passed, tokens = task_means(rows, arm), task_means(rows, arm, "tokens")
    low, high = bootstrap_interval(list(passed.values()))
    arm_rows = [row for row in rows if row["arm"] == arm]
    return {"arm": arm, "tasks": len(passed), "runs": len(arm_rows), "pass_rate": mean(list(passed.values())),
            "low": low, "high": high, "tokens_per_run": mean(list(tokens.values())),
            "runs_that_loaded_a_skill": sum(row["loaded_skill"] for row in arm_rows)}


def retention(held_out: list[dict], learn: list[dict], arm: str, baseline: str) -> dict:
    """Gain on the learning tasks against gain on the held-out tasks (Piao et al., arXiv 2609.39148).

    Retention is the held-out gain minus the learning-task gain. Zero or more: the whole gain carried over.
    """
    gain_learn = paired_difference(learn, arm, baseline)
    gain_held_out = paired_difference(held_out, arm, baseline)
    return {"arm": arm, "gain_learn": gain_learn["difference"], "gain_held_out": gain_held_out["difference"],
            "retention": gain_held_out["difference"] - gain_learn["difference"]}


def repeat_agreement(rows: list[dict], arm: str) -> dict:
    """Share of tasks where two repeats of the same arm disagree: the noise floor for any paired flip count."""
    by_task: dict[str, list[bool]] = {}
    for row in rows:
        if row["arm"] == arm:
            by_task.setdefault(row["task"], []).append(row["passed"])
    repeated = [values for values in by_task.values() if len(values) >= 2]
    return {"arm": arm, "tasks_with_two_repeats": len(repeated),
            "tasks_where_repeats_disagree": sum(len(set(values)) > 1 for values in repeated)}


def learning_stream(runs: Path) -> list[dict]:
    """One row per learning task: outcome, tokens of the task, tokens of the review, and the skill library after it."""
    rows = []
    for path in sorted((runs / "learn").glob("[0-9][0-9]/run.json")):
        record = json.loads(path.read_text())
        skills = sorted(p.parent.name for p in (path.parent / "skills_after").rglob("SKILL.md")
                        if p.parent.name != "hermes-agent")
        sidecar = path.parent / "skills_after" / ".usage.json"
        usage = json.loads(sidecar.read_text()) if sidecar.exists() else {}
        review = record["review_usage"] or {}
        review_tokens = sum(review.get(key, 0) for key in ("input_tokens", "output_tokens", "cache_read_tokens"))
        rows.append({"step": int(path.parent.name), "task": record["task"], "passed": record["status"] == "pass",
                     "task_tokens": record["turn"]["usage"]["total_tokens"], "review_tokens": review_tokens,
                     "review_result": review.get("result"), "skills": skills,
                     "skill_bytes": sum(p.stat().st_size for p in (path.parent / "skills_after").rglob("*.md")
                                        if "hermes-agent" not in p.parts),
                     "patches": sum(entry.get("patch_count", 0) for entry in usage.values()),
                     "in_task_skill_calls": record["turn"]["skill_tool_calls"]})
    return rows


def stream_summary(stream: list[dict]) -> dict:
    """Totals over the learning stream: what the reviews did and what they cost."""
    half = len(stream) // 2
    return {"tasks": len(stream), "passed": sum(row["passed"] for row in stream),
            "passed_first_half": sum(row["passed"] for row in stream[:half]),
            "passed_second_half": sum(row["passed"] for row in stream[half:]),
            "reviews_that_wrote_a_skill": sum(row["review_result"] == "skill" for row in stream),
            "tasks_where_the_agent_loaded_a_skill": sum("skill_view" in row["in_task_skill_calls"] for row in stream),
            "tasks_where_the_agent_edited_a_skill": sum("skill_manage" in row["in_task_skill_calls"] for row in stream),
            "skills_at_the_end": stream[-1]["skills"], "patches_at_the_end": stream[-1]["patches"],
            "skill_bytes_first": stream[0]["skill_bytes"], "skill_bytes_last": stream[-1]["skill_bytes"],
            "task_tokens": sum(row["task_tokens"] for row in stream),
            "review_tokens": sum(row["review_tokens"] for row in stream)}


def failed_in_stream(stream: list[dict], rows: list[dict], arm: str) -> dict:
    """Pass rate of one arm on the learning tasks that Hermes failed while it learned: did the review fix them?"""
    failed = {row["task"] for row in stream if not row["passed"]}
    means = task_means(rows, arm)
    shared = sorted(failed & set(means))
    return {"arm": arm, "tasks": len(shared), "pass_rate": mean([means[t] for t in shared]) if shared else None}


def same_tasks(learn: list[dict], stream: list[dict], baseline: str) -> dict:
    """The learning tasks, rerun fresh with frozen skills.

    learned_1 against no_skills is the effect of writing a skill. learned_30 against learned_1 is the
    effect of 29 rounds of self-improvement on that skill. Both are paired over the same tasks.
    """
    arms = sorted({row["arm"] for row in learn})
    pairs = [(arm, baseline) for arm in arms if arm != baseline]
    if {"learned_1", "learned_30"} <= set(arms):
        pairs.append(("learned_30", "learned_1"))
    return {"arms": [arm_summary(learn, arm) for arm in arms],
            "differences": [paired_difference(learn, a, b) for a, b in pairs],
            "tokens": [paired_difference(learn, a, b, "tokens") for a, b in pairs],
            "repeat_noise": [repeat_agreement(learn, arm) for arm in arms],
            "failed_while_learning": [failed_in_stream(stream, learn, arm) for arm in arms]}


def stored_answers(skill: str, learn_tasks: list[dict], ev) -> list[dict]:
    """Golden formulas or text answers of the learning tasks that appear word for word in a skill.

    A hit means a pass on that task can be recall of its answer and not a better method.
    """
    import openpyxl
    text = skill.replace(" ", "")
    hits = []
    for task in learn_tasks:
        formulas = openpyxl.load_workbook(task["golden"])
        values = openpyxl.load_workbook(task["golden"], data_only=True)
        for part in task["answer_position"].split(","):
            sheet, cells = part.split("!") if "!" in part else (formulas.sheetnames[0], part)
            sheet = sheet.strip("'")
            if sheet not in formulas:
                continue
            for name in ev.generate_cell_names(cells.strip("'")):
                for kind, book in (("formula", formulas), ("value", values)):
                    value = book[sheet][name].value
                    if isinstance(value, str) and len(value) >= 8 and value.replace(" ", "") in text:
                        hits.append({"task": task["id"], "cell": name, "kind": kind, "text": value[:80]})
    return hits


def report(runs: Path, baseline: str) -> dict:
    held_out = load_runs(runs / "evaluate-held_out")
    learn = load_runs(runs / "evaluate-learn") if (runs / "evaluate-learn").exists() else []
    arms = sorted({row["arm"] for row in held_out})
    result = {"held_out": [arm_summary(held_out, arm) for arm in arms],
              "infra_errors": infra_counts(runs / "evaluate-held_out"),
              "against_baseline": [paired_difference(held_out, arm, baseline) for arm in arms if arm != baseline],
              "tokens_against_baseline": [paired_difference(held_out, arm, baseline, "tokens") for arm in arms if arm != baseline],
              "repeat_noise": [repeat_agreement(held_out, arm) for arm in arms],
              "stream": learning_stream(runs)}
    result["stream_summary"] = stream_summary(result["stream"])
    if learn:
        held_out_arms = set(arms)
        result["learn"] = [arm_summary(learn, arm) for arm in sorted({row["arm"] for row in learn})]
        result["retention"] = [retention(held_out, learn, arm, baseline)
                               for arm in sorted({row["arm"] for row in learn} & held_out_arms) if arm != baseline]
        result["same_tasks"] = same_tasks(learn, result["stream"], baseline)
    return result


INK, BLUE, ORANGE, GREEN, GREY, GRID = "#1f2933", "#2f6fde", "#e07b39", "#2e9e6b", "#9aa5b1", "#e4e7eb"


def new_axes(plt, width: float = 7.2, height: float = 3.6, columns: int = 1):
    plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 9, "axes.edgecolor": INK,
                         "axes.labelcolor": INK, "xtick.color": INK, "ytick.color": INK, "text.color": INK})
    figure, axes = plt.subplots(1, columns, figsize=(width, height), dpi=200)
    for axis in ([axes] if columns == 1 else axes):
        axis.spines[["top", "right"]].set_visible(False)
        axis.grid(axis="y", color=GRID, linewidth=0.8)
        axis.set_axisbelow(True)
    return figure, axes


def figures(result: dict, out: Path, arm_steps: dict[str, int], other_arms: dict[str, str]) -> None:
    """Three figures: the held-out curve, the paired differences, and the learning stream."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    out.mkdir(parents=True, exist_ok=True)
    by_arm = {row["arm"]: row for row in result["held_out"]}

    figure, axis = new_axes(plt)
    curve = sorted((step, by_arm[arm]) for arm, step in arm_steps.items() if arm in by_arm)
    steps = [step for step, _ in curve]
    rates = [100 * row["pass_rate"] for _, row in curve]
    axis.fill_between(steps, [100 * row["low"] for _, row in curve], [100 * row["high"] for _, row in curve],
                      color=BLUE, alpha=0.15, linewidth=0)
    axis.plot(steps, rates, color=BLUE, marker="o", label="Skills that Hermes wrote, frozen")
    if "learn" in result:
        learn_by_arm = {row["arm"]: row for row in result["learn"]}
        learn_curve = sorted((step, learn_by_arm[arm]) for arm, step in arm_steps.items() if arm in learn_by_arm)
        axis.plot([s for s, _ in learn_curve], [100 * row["pass_rate"] for _, row in learn_curve], color=GREY,
                  marker="s", linestyle="--", label="Same skills on the learning tasks")
    for (arm, label), colour in zip(other_arms.items(), (ORANGE, GREEN)):
        if arm in by_arm:
            axis.axhline(100 * by_arm[arm]["pass_rate"], color=colour, linestyle=":", label=label)
    axis.set_xticks(steps)
    axis.set_xlabel("Learning tasks completed before the skills were frozen")
    axis.set_ylabel("Held-out pass rate (%)")
    axis.set_title("Held-out pass rate against experience (band: 95% interval over tasks)", loc="left")
    axis.legend(frameon=False, fontsize=8)
    figure.tight_layout()
    figure.savefig(out / "held_out_curve.png")
    plt.close(figure)

    figure, axis = new_axes(plt, height=2.8)
    rows = result["against_baseline"]
    positions = range(len(rows))
    axis.errorbar([100 * row["difference"] for row in rows], list(positions),
                  xerr=[[100 * (row["difference"] - row["low"]) for row in rows],
                        [100 * (row["high"] - row["difference"]) for row in rows]],
                  fmt="o", color=BLUE, capsize=3)
    axis.axvline(0, color=INK, linewidth=0.8)
    axis.set_yticks(list(positions))
    axis.set_yticklabels([f"{row['arm']}  ({row['better']} tasks better, {row['worse']} worse)" for row in rows])
    axis.grid(axis="y", visible=False)
    axis.grid(axis="x", color=GRID, linewidth=0.8)
    axis.set_xlabel("Pass rate minus the no-skill arm on the same tasks (points, 95% interval)")
    axis.set_title("Paired difference from the no-skill arm on held-out tasks", loc="left")
    figure.tight_layout()
    figure.savefig(out / "paired_difference.png")
    plt.close(figure)

    if "same_tasks" in result:
        same = result["same_tasks"]
        figure, (left, right) = new_axes(plt, height=3.2, columns=2)
        order = [arm for arm in ("no_skills", "learned_1", "learned_30") if arm in {r["arm"] for r in same["arms"]}]
        labels = {"no_skills": "No skill", "learned_1": "Skill after\ntask 1", "learned_30": "Skill after\ntask 30"}
        rows_by_arm = {row["arm"]: row for row in same["arms"]}
        values = [100 * rows_by_arm[a]["pass_rate"] for a in order]
        left.bar(range(len(order)), values, color=[GREY, BLUE, BLUE][:len(order)], width=0.6)
        left.errorbar(range(len(order)), values,
                      yerr=[[v - 100 * rows_by_arm[a]["low"] for a, v in zip(order, values)],
                            [100 * rows_by_arm[a]["high"] - v for a, v in zip(order, values)]],
                      fmt="none", color=INK, capsize=3)
        for x, v in enumerate(values):
            left.text(x, 4, f"{v:.1f}%", ha="center", color="white", fontsize=9)
        left.set_xticks(range(len(order)))
        left.set_xticklabels([labels[a] for a in order])
        left.set_ylim(0, 100)
        left.set_ylabel("Pass rate on the learning tasks (%)")
        left.set_title("Fresh runs on the 30 tasks Hermes learned from", loc="left")
        names = {("learned_1", "no_skills"): "Writing a skill\n(task 1 vs none)",
                 ("learned_30", "learned_1"): "29 rounds of\nself-improvement\n(task 30 vs task 1)",
                 ("learned_30", "no_skills"): "Both\n(task 30 vs none)"}
        diffs = [d for d in same["differences"] if (d["arm"], d["baseline"]) in names]
        right.errorbar([100 * d["difference"] for d in diffs], range(len(diffs)),
                       xerr=[[100 * (d["difference"] - d["low"]) for d in diffs],
                             [100 * (d["high"] - d["difference"]) for d in diffs]], fmt="o", color=BLUE, capsize=3)
        right.axvline(0, color=INK, linewidth=0.8)
        right.set_yticks(range(len(diffs)))
        right.set_yticklabels([names[(d["arm"], d["baseline"])] for d in diffs], fontsize=8)
        right.grid(axis="y", visible=False)
        right.grid(axis="x", color=GRID, linewidth=0.8)
        right.set_xlabel("Difference in pass rate (points, 95% interval)")
        right.set_title("Paired over the same 30 tasks", loc="left")
        figure.tight_layout()
        figure.savefig(out / "same_tasks.png")
        plt.close(figure)

    stream = result["stream"]
    figure, (left, right) = new_axes(plt, height=3.2, columns=2)
    left.bar([row["step"] for row in stream], [row["task_tokens"] / 1000 for row in stream], color=BLUE, label="Task")
    left.bar([row["step"] for row in stream], [row["review_tokens"] / 1000 for row in stream],
             bottom=[row["task_tokens"] / 1000 for row in stream], color=ORANGE, label="Background review")
    left.set_xlabel("Learning task")
    left.set_ylabel("Tokens (thousands)")
    left.set_ylim(0, 1.25 * max((row["task_tokens"] + row["review_tokens"]) / 1000 for row in stream))
    left.set_title("Tokens per learning task", loc="left")
    left.legend(frameon=False, fontsize=8, ncol=2, loc="upper left")
    right.step([row["step"] for row in stream], [row["skill_bytes"] / 1000 for row in stream], where="post", color=BLUE)
    right.set_xlabel("Learning task")
    right.set_ylabel("Skill library size (kB)")
    right.set_title(f"Skill library: {len(stream[-1]['skills'])} skill(s), {stream[-1]['patches']} patches", loc="left")
    figure.tight_layout()
    figure.savefig(out / "learning_stream.png")
    plt.close(figure)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("runs", type=Path)
    parser.add_argument("--config", type=Path, default=Path(__file__).resolve().parent / "study.json")
    parser.add_argument("--out", type=Path, default=Path("results"))
    parser.add_argument("--data", type=Path, help="Task data folder; adds the stored-answer check of each checkpoint")
    args = parser.parse_args()
    arms = json.loads(args.config.read_text())["arms"]
    result = report(args.runs, baseline="no_skills")
    if args.data:
        import tasks
        split = json.loads((args.data / "split.json").read_text())
        by_id = {task["id"]: task for task in tasks.load_tasks(args.data)}
        ev = tasks.upstream_module(args.data, "evaluation/evaluation.py")
        result["stored_answers"] = {
            arm: stored_answers("".join(p.read_text() for p in (args.runs / "learn" / f"{spec['checkpoint']:02d}" / "skills_after").rglob("SKILL.md")
                                        if "hermes-agent" not in p.parts),
                                [by_id[t] for t in split["learn"]], ev)
            for arm, spec in arms.items() if spec.get("checkpoint")}
    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / "report.json").write_text(json.dumps(result, indent=1))
    figures(result, args.out / "figures", {arm: spec["checkpoint"] for arm, spec in arms.items() if "checkpoint" in spec},
            {"shipped": "Skill that ships with Hermes"})
    print(json.dumps({key: result[key] for key in ("held_out", "against_baseline", "infra_errors", "stream_summary",
                                                   "same_tasks", "stored_answers") if key in result}, indent=1))


if __name__ == "__main__":
    main()
