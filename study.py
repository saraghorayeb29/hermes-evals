"""Self-improvement study for Hermes Agent: learn on a task stream, freeze the skills, test on held-out tasks.

Commands, in the order of the study:
  fetch      download the pinned benchmark data and grader
  controls   two free checks per task; keeps the tasks whose golden file passes and whose initial file fails
  split      seeded split of the eligible tasks into a learning stream and a held-out set
  learn      one Hermes works through the learning stream with the skill review on; skills are saved after each task
  evaluate   a fresh Hermes per run loads one frozen skill folder and solves a task set, with the review off
Statistics and figures are in analysis.py.
"""
import argparse
import concurrent.futures
import json
import os
import random
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import tasks

REPO = Path(__file__).resolve().parent
USABLE = {"pass", "fail"}
MAX_INFRA_ERRORS_IN_A_ROW = 5
AGENT_LIBRARIES = ("openpyxl", "pandas")


def paths(root: Path) -> dict:
    root = root.resolve()
    return {"source": (root / "hermes-src").resolve(), "agent_site": (root / "agent-site").resolve(), "data": root / "data",
            "runs": root / "runs", "soffice": root / "libreoffice" / "program" / "soffice"}


def check_source(source: Path, ref: str) -> None:
    """Stop unless the Hermes checkout is exactly the pinned commit with no local change."""
    git = lambda *args: subprocess.check_output(["git", "-C", str(source), *args], text=True).strip()
    if git("rev-parse", "HEAD") != ref:
        raise ValueError(f"Hermes checkout is not at the pinned commit {ref}")
    if git("status", "--porcelain", "--untracked-files=no"):
        raise ValueError("Hermes checkout has local changes")


def build_home(home: Path, config: dict, auth_from: Path, skills_from: Path | None, review_interval: int) -> None:
    """A fresh Hermes home: one model, memory off, no bundled skills, and the chosen skill folder.

    The credential is a copy of the provider entry with every refresh token removed, so a run can
    use the access token and can never rotate the owner's login.
    """
    home.mkdir(parents=True)
    provider = config["provider"]
    entries = [dict(entry) for entry in json.loads(auth_from.read_text())["credential_pool"][provider]]
    for entry in entries:
        for key in entry:
            if "refresh" in key.lower() and key != "last_refresh":
                entry[key] = ""
    auth = {"version": 1, "providers": {}, "credential_pool": {provider: entries}, "active_provider": provider}
    descriptor = os.open(home / "auth.json", os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    os.write(descriptor, json.dumps(auth).encode())
    os.close(descriptor)
    (home / ".no-bundled-skills").write_text("")
    (home / "config.yaml").write_text(
        f"_config_version: {config['hermes_config_version']}\n"
        f"model:\n  default: {config['model']}\n  provider: {provider}\n  base_url: {config['base_url']}\n"
        "memory:\n  memory_enabled: false\n  user_profile_enabled: false\n"
        f"skills:\n  creation_nudge_interval: {review_interval}\n"
        "curator:\n  enabled: false\n")
    if skills_from is not None:
        shutil.copytree(skills_from, home / "skills", ignore=shutil.ignore_patterns(".locks", "*.lock"))


def sandbox_argv(root: Path, home: Path, work: Path, command: list[str]) -> list[str]:
    """bubblewrap: the host is read-only, the user's home is empty, and only the run's own folders are writable."""
    user_home, p = Path.home(), paths(root)
    return ["bwrap", "--ro-bind", "/", "/", "--dev", "/dev", "--proc", "/proc", "--tmpfs", "/tmp",
            "--tmpfs", str(user_home),
            "--ro-bind", str(p["source"]), str(p["source"]), "--ro-bind", str(REPO), str(REPO),
            "--ro-bind", str(user_home / ".local/share/uv"), str(user_home / ".local/share/uv"),
            "--ro-bind", str(p["agent_site"]), str(p["agent_site"]),
            "--bind", str(home), str(user_home / ".hermes"), "--bind", str(work), str(user_home / "work"),
            "--chdir", str(user_home / "work"), "--unshare-pid", "--die-with-parent", "--clearenv",
            "--setenv", "HOME", str(user_home), "--setenv", "PATH", "/usr/bin:/bin",
            "--setenv", "HERMES_HOME", str(user_home / ".hermes"), *command]


def check_agent_environment(root: Path) -> None:
    """Stop unless the interpreter that the agent's terminal uses can import the task libraries inside the sandbox.

    Hermes runs the agent's `python3` with its own interpreter. One .pth file in that environment adds the
    folder that holds the task libraries; the Hermes checkout itself stays unchanged.
    """
    venv_site = next((paths(root)["source"] / ".venv" / "lib").glob("python3.*")) / "site-packages"
    (venv_site / "agent-site.pth").write_text(f"{paths(root)['agent_site']}\n")
    with tempfile.TemporaryDirectory(dir=root) as scratch:
        home, work = Path(scratch) / "home", Path(scratch) / "work"
        home.mkdir()
        work.mkdir()
        command = [str(paths(root)["source"] / ".venv/bin/python"), "-c", "import " + ", ".join(AGENT_LIBRARIES)]
        result = subprocess.run(sandbox_argv(root, home, work, command), capture_output=True, text=True)
    if result.returncode != 0:
        raise SystemExit(f"the agent's interpreter cannot import {AGENT_LIBRARIES}: {result.stderr.strip()[-300:]}")


def missing_library(trace: Path) -> str | None:
    """The task library that the agent's terminal failed to import in this run, if any."""
    text = trace.read_text(errors="replace") if trace.exists() else ""
    return next((name for name in AGENT_LIBRARIES if f"No module named '{name}'" in text), None)


def classify(turn: dict | None, exit_code: int | None, grade: dict | None, missing: str | None = None) -> tuple[str, str]:
    """pass or fail when the agent ran in a sound environment and the grader ran; infra_error for every other case."""
    if missing:
        return "infra_error", f"the agent's terminal could not import {missing}"
    if exit_code is None:
        return "infra_error", "wall-clock timeout"
    if exit_code != 0 or turn is None:
        return "infra_error", f"driver exit {exit_code}"
    if turn["usage"].get("failed"):
        return "infra_error", "model call failed"
    return grade["status"], grade["detail"]


def run_session(root: Path, config: dict, auth_from: Path, run_dir: Path, task: dict,
                skills_from: Path | None, review: str, keep_skills: bool) -> dict:
    """One Hermes session on one task in a fresh home. Writes run.json and returns it."""
    p = paths(root)
    check_source(p["source"], config["hermes_ref"])
    home, work = run_dir / "home", run_dir / "work"
    work.mkdir(parents=True)
    build_home(home, config, auth_from, skills_from, config["review_interval"])
    shutil.copyfile(task["initial"], work / "input.xlsx")
    inside = Path.home() / "work"
    (work / "prompt.txt").write_text(tasks.prompt(p["data"], task, str(inside / "input.xlsx"), str(inside / "output.xlsx")))
    command = [str(p["source"] / ".venv/bin/python"), str(REPO / "hermes_turn.py"), str(inside), review,
               str(config["max_iterations"])]
    try:
        with (run_dir / "driver.log").open("w") as log:
            exit_code = subprocess.run(sandbox_argv(root, home, work, command), stdout=log, stderr=log,
                                       stdin=subprocess.DEVNULL, timeout=config["timeout_seconds"]).returncode
    except subprocess.TimeoutExpired:
        exit_code = None
    turn = json.loads((work / "turn.json").read_text()) if (work / "turn.json").exists() else None
    grade = tasks.grade(p["data"], task, work / "output.xlsx", str(p["soffice"])) if exit_code == 0 and turn else None
    status, detail = classify(turn, exit_code, grade, missing_library(work / "trace.json"))
    if keep_skills and (home / "skills").exists():
        shutil.copytree(home / "skills", run_dir / "skills_after", ignore=shutil.ignore_patterns(".locks", "*.lock"))
    if (home / "logs" / "agent.log").exists():
        shutil.copyfile(home / "logs" / "agent.log", run_dir / "agent.log")
    shutil.rmtree(home)
    record = {"task": task["id"], "instruction_type": task["instruction_type"], "status": status,
              "detail": detail, "review": review, "turn": turn, "review_usage": review_usage(run_dir / "agent.log")}
    (run_dir / "run.json").write_text(json.dumps(record, indent=1))
    return record


REVIEW_LOG = re.compile(r"Background review complete: thread=bg-review calls=(\d+) in=(\d+) out=(\d+) cache_read=(\d+) result=(\S+)")


def review_usage(log: Path) -> dict | None:
    """Model calls and tokens of the background review, from the line Hermes logs when the review ends."""
    found = REVIEW_LOG.search(log.read_text(errors="replace")) if log.exists() else None
    if not found:
        return None
    calls, tokens_in, tokens_out, cache_read = map(int, found.groups()[:4])
    return {"api_calls": calls, "input_tokens": tokens_in, "output_tokens": tokens_out,
            "cache_read_tokens": cache_read, "result": found.group(5)}


def next_attempt_dir(run_dir: Path) -> Path:
    """Keep an earlier infrastructure failure beside the new attempt; never overwrite a trace."""
    if run_dir.exists():
        number = len(list(run_dir.parent.glob(run_dir.name + ".infra*"))) + 1
        run_dir.rename(run_dir.with_name(f"{run_dir.name}.infra{number}"))
    return run_dir


def usable_record(run_dir: Path) -> dict | None:
    path = run_dir / "run.json"
    record = json.loads(path.read_text()) if path.exists() else None
    return record if record and record["status"] in USABLE else None


def quota_reached(config: dict) -> str | None:
    """Stop reason when the subscription window is past the configured limit, else None."""
    guard = config.get("quota_guard")
    if not guard:
        return None
    report = json.loads(subprocess.check_output(["hermes", "usage", "--provider", config["provider"], "--json"], text=True))
    for window in report["windows"]:
        limit = guard.get(window["label"].lower())
        if limit is not None and window["used_percent"] is not None and window["used_percent"] >= limit:
            return f"{window['label']} window at {window['used_percent']}% (limit {limit}%)"
    return None


def checkpoint(root: Path, step: int) -> Path | None:
    """The skill folder after `step` learning tasks. Step 0 is the empty library."""
    return None if step == 0 else paths(root)["runs"] / "learn" / f"{step:02d}" / "skills_after"


def cmd_learn(args, config, split, by_id) -> None:
    """Sequential: each task starts from the skills that the previous task left."""
    for step, task_id in enumerate(split["learn"], start=1):
        run_dir = paths(args.root)["runs"] / "learn" / f"{step:02d}"
        if usable_record(run_dir):
            continue
        if reason := quota_reached(config):
            raise SystemExit(f"stopped before learning task {step}: {reason}")
        for _ in range(3):
            record = run_session(args.root, config, args.auth_from, next_attempt_dir(run_dir), by_id[task_id],
                                 checkpoint(args.root, step - 1), "on", keep_skills=True)
            if record["status"] in USABLE:
                break
        else:
            raise SystemExit(f"learning task {step} had three infrastructure errors; the stream stops here")
        print(step, task_id, record["status"], "review:", (record["review_usage"] or {}).get("result"), flush=True)


def arm_skills(root: Path, config: dict, arm: dict) -> Path | None:
    if "checkpoint" in arm:
        return checkpoint(root, arm["checkpoint"])
    return None if arm["shipped_skill"] is None else staged_shipped_skill(root, arm["shipped_skill"])


def staged_shipped_skill(root: Path, relative: str) -> Path:
    """A skill folder that holds one skill copied unchanged from the pinned Hermes checkout."""
    staged = paths(root)["runs"] / "shipped" / Path(relative).name
    if not staged.exists():
        shutil.copytree(paths(root)["source"] / relative, staged / Path(*Path(relative).parts[1:]))
    return staged


def schedule(arms: list[str], task_ids: list[str], repeats: int, seed: int) -> list[tuple[str, str, int]]:
    """Every (arm, task, repeat) in one seeded order, so an early stop leaves each arm with a similar share."""
    runs = [(arm, task_id, repeat) for repeat in range(1, repeats + 1) for task_id in task_ids for arm in arms]
    random.Random(seed).shuffle(runs)
    return runs


def cmd_evaluate(args, config, split, by_id) -> None:
    """Frozen skills, review off, a fresh home per run."""
    out = paths(args.root)["runs"] / f"evaluate-{args.tasks}"
    arms = {name: config["arms"][name] for name in (args.arms or config["arms"])}
    todo = [(arm, task_id, repeat, out / arm / task_id / f"rep{repeat}")
            for arm, task_id, repeat in schedule(sorted(arms), split[args.tasks], args.repeats, split["seed"])]
    todo = [item for item in todo if not usable_record(item[3])]
    print(f"{len(todo)} runs to do", flush=True)
    infra_in_a_row = 0

    def one(item):
        arm, task_id, _, run_dir = item
        return run_session(args.root, config, args.auth_from, next_attempt_dir(run_dir), by_id[task_id],
                           arm_skills(args.root, config, arms[arm]), "off", keep_skills=False)

    for start in range(0, len(todo), args.batch):
        if reason := quota_reached(config):
            raise SystemExit(f"stopped after {start} runs: {reason}")
        batch = todo[start:start + args.batch]
        with concurrent.futures.ThreadPoolExecutor(args.workers) as pool:
            for item, record in zip(batch, pool.map(one, batch)):
                infra_in_a_row = infra_in_a_row + 1 if record["status"] == "infra_error" else 0
                print(*item[:3], record["status"], record["detail"], flush=True)
        if infra_in_a_row >= MAX_INFRA_ERRORS_IN_A_ROW:
            raise SystemExit(f"stopped: {infra_in_a_row} infrastructure errors in a row")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--root", type=Path, default=Path.home() / "hermes-evals-study")
    parser.add_argument("--config", type=Path, default=REPO / "study.json")
    parser.add_argument("--auth-from", type=Path, default=Path.home() / ".hermes" / "auth.json")
    commands = parser.add_subparsers(dest="command", required=True)
    for name in ("fetch", "controls", "split", "learn"):
        commands.add_parser(name)
    evaluate = commands.add_parser("evaluate")
    evaluate.add_argument("--tasks", choices=["held_out", "learn"], default="held_out")
    evaluate.add_argument("--arms", nargs="+")
    evaluate.add_argument("--repeats", type=int, default=2)
    evaluate.add_argument("--workers", type=int, default=2)
    evaluate.add_argument("--batch", type=int, default=10)
    args = parser.parse_args()
    config, p = json.loads(args.config.read_text()), paths(args.root)
    if args.command == "fetch":
        tasks.fetch(p["data"])
        return
    if args.command == "controls":
        rows = tasks.controls(p["data"], tasks.load_tasks(p["data"]), str(p["soffice"]))
        (p["data"] / "controls.json").write_text(json.dumps(rows, indent=1))
        print(sum(row["eligible"] for row in rows), "of", len(rows), "tasks eligible")
        return
    if args.command == "split":
        rows = json.loads((p["data"] / "controls.json").read_text())
        result = tasks.split(rows, config["seed"], config["learn_tasks"], config["held_out_tasks"])
        (p["data"] / "split.json").write_text(json.dumps(result, indent=1))
        print(len(result["learn"]), "learning tasks,", len(result["held_out"]), "held-out tasks")
        return
    split = json.loads((p["data"] / "split.json").read_text())
    by_id = {task["id"]: task for task in tasks.load_tasks(p["data"])}
    p["runs"].mkdir(parents=True, exist_ok=True)
    check_agent_environment(args.root)
    stamp = time.strftime("%Y%m%dT%H%M%SZ", time.gmtime())
    (p["runs"] / f"manifest-{args.command}-{stamp}.json").write_text(json.dumps({
        "config": config, "split": split, "argv": sys.argv[1:],
        "study_commit": subprocess.run(["git", "-C", str(REPO), "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()}, indent=1))
    {"learn": cmd_learn, "evaluate": cmd_evaluate}[args.command](args, config, split, by_id)


if __name__ == "__main__":
    sys.exit(main())
