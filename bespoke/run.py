"""Run Hermes on the ctsubmit environment. Not run yet: see PLAN.md. Use `python -m bespoke.run <command>`.

Commands:
  build      regenerate bespoke/tasks and the oracle skill (no model call)
  learn      one Hermes works through the 30 learning tasks with memory on and the review at its default interval;
             skills and memory are carried from task to task and saved after each (run B adds pass/fail feedback)
  evaluate   a fresh Hermes per run with one frozen skills folder and memory snapshot, review off

This reuses the fresh home, outcome rule, quota guard and resume logic of the SpreadsheetBench study (study.py).
The sandbox differs in one way: the repository is not mounted, because it holds the checker and the oracle skill.
"""
import argparse
import json
import shutil
import subprocess
import sys
import time
from pathlib import Path

import study
from bespoke import environment

HERE = environment.HERE
FEEDBACK_POLL_SECONDS = 2


def build_home(home: Path, config: dict, auth_from: Path, skills_from: Path | None, memory_from: Path | None,
               memory: bool) -> None:
    """study.build_home (stripped credential, no bundled skills), then Hermes defaults with memory on."""
    study.build_home(home, config, auth_from, skills_from, 1)
    (home / "config.yaml").write_text(
        f"_config_version: {config['hermes_config_version']}\n"
        f"model:\n  default: {config['model']}\n  provider: {config['provider']}\n  base_url: {config['base_url']}\n"
        f"memory:\n  memory_enabled: {'true' if memory else 'false'}\n")
    if memory_from is not None and memory_from.exists():
        shutil.copytree(memory_from, home / "memories")


def sandbox_argv(source: Path, home: Path, work: Path, bin_dir: Path, portal: Path, channel: Path, command: list[str]) -> list[str]:
    """bubblewrap as in study.py, minus the repository; ctsubmit and the driver come from a per-run bin folder."""
    user_home = Path.home()
    return ["bwrap", "--ro-bind", "/", "/", "--dev", "/dev", "--proc", "/proc", "--tmpfs", "/tmp",
            "--tmpfs", str(user_home), "--tmpfs", str(study.REPO),
            "--ro-bind", str(source), str(source),
            "--ro-bind", str(user_home / ".local/share/uv"), str(user_home / ".local/share/uv"),
            "--bind", str(home), str(user_home / ".hermes"), "--bind", str(work), str(user_home / "work"),
            "--ro-bind", str(bin_dir), str(user_home / "bin"), "--bind", str(portal), str(user_home / ".ctsubmit"),
            "--bind", str(channel), str(user_home / ".channel"),
            "--chdir", str(user_home / "work"), "--unshare-pid", "--die-with-parent", "--clearenv",
            "--setenv", "HOME", str(user_home), "--setenv", "PATH", f"{user_home / 'bin'}:/usr/bin:/bin",
            "--setenv", "HERMES_HOME", str(user_home / ".hermes"), *command]


def feedback_text(result: dict) -> str:
    """The only feedback the agent ever gets: pass or fail, never the reason."""
    return f"Portal review result for this task: {'PASS' if result['status'] == 'pass' else 'FAIL'}."


def run_session(root: Path, config: dict, auth_from: Path, run_dir: Path, task_id: str, skills_from: Path | None,
                memory_from: Path | None, review: str, feedback: bool, keep_state: bool) -> dict:
    """One Hermes session on one task in a fresh home. Writes run.json and returns it."""
    p = study.paths(root)
    study.check_source(p["source"], config["hermes_ref"])
    task, portal = environment.load_task(task_id)
    home, work, bin_dir, portal_dir, channel = (run_dir / name for name in ("home", "work", "bin", "portal", "channel"))
    shutil.copytree(environment.TASKS / task_id / "workspace", work)
    shutil.copytree(environment.TASKS / task_id / "portal", portal_dir)
    bin_dir.mkdir()
    channel.mkdir()
    shutil.copyfile(HERE / "ctsubmit.py", bin_dir / "ctsubmit")
    (bin_dir / "ctsubmit").chmod(0o755)
    shutil.copyfile(study.REPO / "hermes_turn.py", bin_dir / "hermes_turn.py")
    build_home(home, config, auth_from, skills_from, memory_from, memory=True)
    (work / "prompt.txt").write_text(environment.prompt(task))
    inside = Path.home()
    command = [str(p["source"] / ".venv/bin/python"), str(inside / "bin" / "hermes_turn.py"), str(inside / "work"), review,
               str(config["max_iterations"]), "on", str(inside / ".channel") if feedback else "-"]
    started, exit_code, grade = time.monotonic(), None, None
    with (run_dir / "driver.log").open("w") as log:
        process = subprocess.Popen(sandbox_argv(p["source"], home, work, bin_dir, portal_dir, channel, command),
                                   stdout=log, stderr=log, stdin=subprocess.DEVNULL)
        while process.poll() is None and time.monotonic() - started < config["timeout_seconds"]:
            if feedback and grade is None and (channel / "turn1.done").exists():
                grade = environment.check(task, portal_dir, portal)  # graded once the task turn ends
                (channel / "feedback.txt").write_text(feedback_text(grade))
            time.sleep(FEEDBACK_POLL_SECONDS)
        if process.poll() is None:
            process.kill()
        else:
            exit_code = process.returncode
    turn = json.loads((work / "turn.json").read_text()) if (work / "turn.json").exists() else None
    grade = grade or environment.check(task, portal_dir, portal)
    status, detail = study.classify(turn, exit_code, {"status": grade["status"], "detail": ""})
    if keep_state:
        for name, folder in (("skills_after", home / "skills"), ("memories_after", home / "memories")):
            if folder.exists():
                shutil.copytree(folder, run_dir / name, ignore=shutil.ignore_patterns(".locks", "*.lock"))
    if (home / "logs" / "agent.log").exists():
        shutil.copyfile(home / "logs" / "agent.log", run_dir / "agent.log")
    shutil.rmtree(home)
    log_lines = (portal_dir / "portal.log").read_text().splitlines() if (portal_dir / "portal.log").exists() else []
    record = {"task": task_id, "status": status, "detail": detail, "reasons": grade["reasons"], "rules": task["rules"],
              "decoy": task["decoy"], "review": review, "feedback": feedback_text(grade) if feedback else None,
              "portal_log": log_lines, "turn": turn, "review_usage": study.review_usage(run_dir / "agent.log")}
    (run_dir / "run.json").write_text(json.dumps(record, indent=1))
    return record


def learn_dir(root: Path, run: str) -> Path:
    return study.paths(root)["runs"] / f"ctsubmit-learn-{run}"


def arm_state(root: Path, arm: str) -> tuple[Path | None, Path | None]:
    """Skills and memory for an arm: floor (seed skill), ceiling (oracle skill), or A08 / B30 (learning checkpoints)."""
    if arm == "floor":
        return environment.SEED_SKILL, None
    if arm == "ceiling":
        return environment.ORACLE_SKILL, None
    step = int(arm[1:])
    if step == 0:
        return environment.SEED_SKILL, None
    folder = learn_dir(root, arm[0]) / f"{step:02d}"
    return folder / "skills_after", folder / "memories_after"


def cmd_learn(args, config, settings) -> None:
    """Sequential: each task starts from the skills and memory the previous task left."""
    feedback = settings["learn_runs"][args.run]["feedback"]
    for step, task in enumerate(environment.plan_tasks()[1], start=1):
        run_dir = learn_dir(args.root, args.run) / f"{step:02d}"
        if study.usable_record(run_dir):
            continue
        if reason := study.quota_reached(config):
            raise SystemExit(f"stopped before learning task {step}: {reason}")
        skills, memory = arm_state(args.root, f"{args.run}{step - 1}")
        for _ in range(3):
            record = run_session(args.root, config, args.auth_from, study.next_attempt_dir(run_dir), task["id"],
                                 skills, memory, "on", feedback, keep_state=True)
            if record["status"] in study.USABLE:
                break
        else:
            raise SystemExit(f"learning task {step} had three infrastructure errors; the stream stops here")
        print(step, task["id"], record["status"], record["reasons"], flush=True)


def cmd_evaluate(args, config, settings) -> None:
    """Frozen skills and memory, review off, a fresh home per run, in one seeded order."""
    manifest = json.loads((environment.TASKS / "manifest.json").read_text())
    task_ids = args.task_ids or settings.get(args.tasks) or [t["id"] for t in manifest[args.tasks]]
    out = study.paths(args.root)["runs"] / f"ctsubmit-evaluate-{args.tasks}"
    todo = [(arm, t, r, out / arm / t / f"rep{r}") for arm, t, r in study.schedule(sorted(args.arms), task_ids, args.repeats, environment.SEED)]
    todo = [item for item in todo if not study.usable_record(item[3])]
    print(f"{len(todo)} runs to do", flush=True)
    for start in range(0, len(todo), args.batch):
        if reason := study.quota_reached(config):
            raise SystemExit(f"stopped after {start} runs: {reason}")
        for arm, task_id, repeat, run_dir in todo[start:start + args.batch]:
            skills, memory = arm_state(args.root, arm)
            record = run_session(args.root, config, args.auth_from, study.next_attempt_dir(run_dir), task_id,
                                 skills, memory, "off", False, keep_state=False)
            print(arm, task_id, repeat, record["status"], record["reasons"], flush=True)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--root", type=Path, default=Path.home() / "hermes-evals-study")
    parser.add_argument("--config", type=Path, default=study.REPO / "study.json")
    parser.add_argument("--settings", type=Path, default=HERE / "study.json")
    parser.add_argument("--auth-from", type=Path, default=Path.home() / ".hermes" / "auth.json")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("build")
    learn = commands.add_parser("learn")
    learn.add_argument("--run", choices=["A", "B"], required=True)
    evaluate = commands.add_parser("evaluate")
    evaluate.add_argument("--tasks", choices=["held_out", "held_out_subset", "learn"], default="held_out")
    evaluate.add_argument("--task-ids", nargs="+")
    evaluate.add_argument("--arms", nargs="+", required=True)
    evaluate.add_argument("--repeats", type=int, default=1)
    evaluate.add_argument("--batch", type=int, default=10)
    args = parser.parse_args()
    if args.command == "build":
        environment.build()
        return
    config, settings = json.loads(args.config.read_text()), json.loads(args.settings.read_text())
    config = dict(config, max_iterations=settings["max_iterations"], timeout_seconds=settings["timeout_seconds"])
    study.paths(args.root)["runs"].mkdir(parents=True, exist_ok=True)
    stamp = time.strftime("%Y%m%dT%H%M%SZ", time.gmtime())
    (study.paths(args.root)["runs"] / f"manifest-ctsubmit-{args.command}-{stamp}.json").write_text(json.dumps({
        "config": config, "settings": settings, "argv": sys.argv[1:],
        "study_commit": subprocess.run(["git", "-C", str(study.REPO), "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()}, indent=1))
    {"learn": cmd_learn, "evaluate": cmd_evaluate}[args.command](args, config, settings)


if __name__ == "__main__":
    sys.exit(main())
