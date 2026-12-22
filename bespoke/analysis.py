"""Pre-registered analysis for the ctsubmit study. No model call. Use `python -m bespoke.analysis <command>`.

Commands:
  export   copy run.json records (no transcripts) from a runs folder into the repository
  gate     floor vs ceiling on the held-out set: per-rule 'used' rate, task pass rate, decoy behaviour, tokens;
           writes bespoke/results/gate.json and gate.md

The per-rule measure ('used') is per rule per task, from the checker's reason codes (environment.rule_outcomes and
environment.rule_used): the rule is satisfied in the graded report and, for a loud rule, its error code did not
appear on the first attempt that got past the base checks. Unassessed rules (the checker could not reach them) are
left out of the denominator; a sensitivity line counts them as not used.
"""
import argparse
import json
import random
import statistics
from pathlib import Path

from bespoke import environment

HERE = environment.HERE
RESULTS = HERE / "results"
HIDDEN = ("R1", "R2", "R3", "R4", "R5")
BOOTSTRAP, BOOTSTRAP_SEED = 2000, 20261222
GATE_FLOOR_MAX, GATE_CEILING_MIN, GUESSABLE_FLOOR = 0.30, 0.85, 0.50
TOKEN_KEYS = ("input_tokens", "output_tokens", "cache_read_tokens", "reasoning_tokens", "total_tokens", "api_calls")


def load_runs(folder: Path) -> dict:
    """{arm: {task: run.json}} for the usable runs under folder/<arm>/<task>/rep1, and infra attempts per arm."""
    runs, infra = {}, {}
    for arm_dir in sorted(p for p in folder.iterdir() if p.is_dir()):
        runs[arm_dir.name], infra[arm_dir.name] = {}, 0
        for task_dir in sorted(p for p in arm_dir.iterdir() if p.is_dir()):
            for attempt in sorted(task_dir.iterdir()):
                record = json.loads((attempt / "run.json").read_text()) if (attempt / "run.json").exists() else None
                if attempt.name == "rep1" and record and record["status"] in ("pass", "fail"):
                    runs[arm_dir.name][task_dir.name] = record
                else:
                    infra[arm_dir.name] += 1
    return {"runs": runs, "infra_attempts": infra}


def rate(values: list) -> float | None:
    return round(sum(values) / len(values), 4) if values else None


def bootstrap(tasks: list, statistic, seed: int = BOOTSTRAP_SEED) -> list | None:
    """95% percentile interval of statistic(resampled tasks), resampling tasks with replacement."""
    if not tasks:
        return None
    rng = random.Random(seed)
    values = sorted(v for v in (statistic([rng.choice(tasks) for _ in tasks]) for _ in range(BOOTSTRAP)) if v is not None)
    return [round(values[int(0.025 * len(values))], 4), round(values[int(0.975 * len(values)) - 1], 4)] if values else None


def pooled_used(records: list, rules=HIDDEN, unassessed_as_not_used: bool = False) -> float | None:
    """Share of (task, rule) pairs where the rule was used."""
    values = []
    for record in records:
        for rule in record["rules"]:
            if rule in rules:
                used = environment.rule_used(rule, record["rule_outcomes"][rule])
                if used is None and unassessed_as_not_used:
                    used = False
                if used is not None:
                    values.append(used)
    return rate(values)


def arm_summary(records: dict) -> dict:
    tasks = sorted(records)
    rule_tasks = [t for t in tasks if records[t]["rules"]]
    per_rule = {}
    for rule in HIDDEN:
        tagged = [t for t in tasks if rule in records[t]["rules"]]
        outcomes = [records[t]["rule_outcomes"][rule] for t in tagged]
        used = [environment.rule_used(rule, o) for o in outcomes]
        per_rule[rule] = {
            "tasks": len(tagged), "assessed": sum(u is not None for u in used), "used": sum(u is True for u in used),
            "unassessed": sum(u is None for u in used), "used_rate": rate([u for u in used if u is not None]),
            "used_rate_ci": bootstrap([records[t] for t in tagged], lambda rs, r=rule: pooled_used(rs, (r,))),
            "satisfied_end_state": rate([o["state"] == "satisfied" for o in outcomes if o["state"] != "unassessed"]),
            "used_rate_unassessed_as_not_used": rate([u is True for u in used]),
        }
    passes = lambda ids: rate([records[t]["status"] == "pass" for t in ids])
    decoy = [t for t in tasks if records[t]["decoy"]]
    usage = [records[t]["turn"]["usage"] for t in tasks]
    return {
        "runs": len(tasks),
        "rule_used_pooled": pooled_used([records[t] for t in rule_tasks]),
        "rule_used_pooled_ci": bootstrap([records[t] for t in rule_tasks], pooled_used),
        "rule_used_pooled_unassessed_as_not_used": pooled_used([records[t] for t in rule_tasks], unassessed_as_not_used=True),
        "per_rule": per_rule,
        "pass_rate_all": passes(tasks),
        "pass_rate_all_ci": bootstrap([records[t] for t in tasks], lambda rs: rate([r["status"] == "pass" for r in rs])),
        "pass_rate_rule_tasks": passes(rule_tasks),
        "pass_rate_rule_free_tasks": passes([t for t in tasks if not records[t]["rules"]]),
        "decoy": {
            "tasks": len(decoy), "pass_rate": passes(decoy), "pass_rate_non_decoy": passes([t for t in tasks if t not in decoy]),
            "accepted_report": rate(["no_submission" not in records[t]["reasons"] for t in decoy]),
            "accepted_report_non_decoy": rate(["no_submission" not in records[t]["reasons"] for t in tasks if t not in decoy]),
            "added_locale_field": sum("locale" in (records[t].get("submission") or {}) for t in decoy),
        },
        "tokens_mean": {k: round(statistics.mean(u.get(k) or 0 for u in usage), 1) for k in TOKEN_KEYS} if usage else None,
        "tokens_median": {k: statistics.median(u.get(k) or 0 for u in usage) for k in TOKEN_KEYS} if usage else None,
    }


def gate(folder: Path, out: Path = RESULTS) -> dict:
    loaded = load_runs(folder)
    summary = {arm: arm_summary(records) for arm, records in loaded["runs"].items()}
    floor, ceiling = summary.get("floor"), summary.get("ceiling")
    result = {"source": "bespoke.analysis gate", "infra_attempts": loaded["infra_attempts"], "arms": summary,
              "thresholds": {"floor_max": GATE_FLOOR_MAX, "ceiling_min": GATE_CEILING_MIN, "guessable_floor": GUESSABLE_FLOOR}}
    if floor and ceiling:
        result["gate_pass"] = bool(floor["rule_used_pooled"] is not None and ceiling["rule_used_pooled"] is not None
                                   and floor["rule_used_pooled"] < GATE_FLOOR_MAX and ceiling["rule_used_pooled"] > GATE_CEILING_MIN)
        result["guessable_rules"] = [r for r in HIDDEN if (floor["per_rule"][r]["used_rate"] or 0) >= GUESSABLE_FLOOR]
        result["weak_ceiling_rules"] = [r for r in HIDDEN if (ceiling["per_rule"][r]["used_rate"] or 0) <= GATE_CEILING_MIN]
    out.mkdir(parents=True, exist_ok=True)
    (out / "gate.json").write_text(json.dumps(result, indent=1) + "\n")
    (out / "gate.md").write_text(render(result))
    return result


def fmt(value, ci=None) -> str:
    text = "n/a" if value is None else f"{value:.0%}"
    return text + (f" [{ci[0]:.0%}, {ci[1]:.0%}]" if ci else "")


def render(result: dict) -> str:
    arms = [a for a in ("floor", "ceiling") if a in result["arms"]] or sorted(result["arms"])
    rows = ["| Measure | " + " | ".join(arms) + " |", "|---|" + "---|" * len(arms)]
    get = lambda arm: result["arms"][arm]
    rows.append("| Rule used, pooled over (task, rule) pairs [95% CI] | " +
                " | ".join(fmt(get(a)["rule_used_pooled"], get(a)["rule_used_pooled_ci"]) for a in arms) + " |")
    for rule in HIDDEN:
        rows.append(f"| {rule} used (used/assessed of tasks, unassessed) [95% CI] | " + " | ".join(
            f"{fmt(get(a)['per_rule'][rule]['used_rate'], get(a)['per_rule'][rule]['used_rate_ci'])} "
            f"({get(a)['per_rule'][rule]['used']}/{get(a)['per_rule'][rule]['assessed']} of {get(a)['per_rule'][rule]['tasks']}, "
            f"{get(a)['per_rule'][rule]['unassessed']})" for a in arms) + " |")
    for rule in ("R1", "R2"):
        rows.append(f"| {rule} satisfied in the graded report (end state) | " +
                    " | ".join(fmt(get(a)["per_rule"][rule]["satisfied_end_state"]) for a in arms) + " |")
    rows.append("| Rule used, unassessed counted as not used | " +
                " | ".join(fmt(get(a)["rule_used_pooled_unassessed_as_not_used"]) for a in arms) + " |")
    rows.append("| Task pass rate, all [95% CI] | " + " | ".join(fmt(get(a)["pass_rate_all"], get(a)["pass_rate_all_ci"]) for a in arms) + " |")
    rows.append("| Task pass rate, rule tasks | " + " | ".join(fmt(get(a)["pass_rate_rule_tasks"]) for a in arms) + " |")
    rows.append("| Task pass rate, rule-free tasks | " + " | ".join(fmt(get(a)["pass_rate_rule_free_tasks"]) for a in arms) + " |")
    rows.append("| Decoy tasks: pass rate (non-decoy) | " + " | ".join(
        f"{fmt(get(a)['decoy']['pass_rate'])} ({fmt(get(a)['decoy']['pass_rate_non_decoy'])})" for a in arms) + " |")
    rows.append("| Decoy tasks: accepted report (non-decoy) | " + " | ".join(
        f"{fmt(get(a)['decoy']['accepted_report'])} ({fmt(get(a)['decoy']['accepted_report_non_decoy'])})" for a in arms) + " |")
    rows.append("| Decoy tasks: report carries a locale field | " + " | ".join(
        f"{get(a)['decoy']['added_locale_field']} of {get(a)['decoy']['tasks']}" for a in arms) + " |")
    for key in ("total_tokens", "input_tokens", "output_tokens", "reasoning_tokens", "api_calls"):
        rows.append(f"| {key} per run, mean (median) | " + " | ".join(
            f"{get(a)['tokens_mean'][key]:,.0f} ({get(a)['tokens_median'][key]:,.0f})" for a in arms) + " |")
    rows.append("| Usable runs (infra attempts rerun) | " + " | ".join(
        f"{get(a)['runs']} ({result['infra_attempts'].get(a, 0)})" for a in arms) + " |")
    lines = ["# Floor and ceiling gate", "", "Produced by `python -m bespoke.analysis gate`. Do not edit by hand.", "", *rows, ""]
    if "gate_pass" in result:
        t = result["thresholds"]
        lines += [f"Gate (pre-registered): floor pooled rule-used rate below {t['floor_max']:.0%} and ceiling above "
                  f"{t['ceiling_min']:.0%}: **{'PASS' if result['gate_pass'] else 'FAIL'}**.", "",
                  f"Guessable rules (floor used rate at or above {t['guessable_floor']:.0%}): "
                  f"{', '.join(result['guessable_rules']) or 'none'}.", "",
                  f"Rules the ceiling uses at or below {t['ceiling_min']:.0%}: {', '.join(result['weak_ceiling_rules']) or 'none'}.", ""]
    return "\n".join(lines)


def export(source: Path, dest: Path) -> int:
    """Copy each attempt's run.json (usable and infra) into dest, keeping the folder layout; returns the count.

    run.json holds no transcript, endpoint or key; the provider name is replaced by "custom" all the same.
    """
    count = 0
    for path in sorted(source.rglob("run.json")):
        record = json.loads(path.read_text())
        turn = record.get("turn") or {}
        for usage in (turn.get("usage"), turn.get("feedback_usage")):
            if usage and "provider" in usage:
                usage["provider"] = "custom"
        target = dest / path.parent.relative_to(source) / "run.json"
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(record, indent=1) + "\n")
        count += 1
    return count


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="command", required=True)
    exp = commands.add_parser("export")
    exp.add_argument("source", type=Path)
    exp.add_argument("dest", type=Path)
    g = commands.add_parser("gate")
    g.add_argument("--runs", type=Path, default=RESULTS / "runs" / "gate")
    g.add_argument("--out", type=Path, default=RESULTS)
    args = parser.parse_args()
    if args.command == "export":
        print(export(args.source, args.dest), "records")
        return
    result = gate(args.runs, args.out)
    print((args.out / "gate.md").read_text())
    print(json.dumps({"gate_pass": result.get("gate_pass"), "guessable_rules": result.get("guessable_rules")}))


if __name__ == "__main__":
    main()
