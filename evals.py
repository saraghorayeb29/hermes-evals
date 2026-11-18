import argparse
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import uuid
from datetime import datetime, timezone

ROOT = Path(__file__).resolve().parent

# Read source as data; never import Hermes during free validation.
SOURCE_CHECK = """import ast, hashlib, json, pathlib, sys
root = pathlib.Path(sys.argv[1])
result = {}
for name in ('hermes_cli/goals.py', 'hermes_cli/_parser.py'):
    raw = (root / name).read_bytes()
    tree = ast.parse(raw, filename=name)
    result[name] = {'sha256': hashlib.sha256(raw).hexdigest(),
                   'functions': [n.name for n in tree.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))]}
assert 'judge_goal' in result['hermes_cli/goals.py']['functions']
print(json.dumps(result, sort_keys=True))
"""


def git(source, *args):
    return subprocess.check_output(["git", "-C", str(source), *args], text=True,
                                   stderr=subprocess.PIPE).strip()


def run(study, output, mode, allow_model_run=False):
    output = Path(output).resolve()
    if not output.is_relative_to(ROOT):
        raise ValueError("output must stay inside this repository")
    directory = output / (datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ") + "-" + uuid.uuid4().hex)
    directory.mkdir(parents=True)
    record = {"study": study, "mode": mode, "command": None, "cwd": None,
              "actual_ref": None, "source_status": None, "exit_code": None,
              "execution_status": "infra_error", "task_outcome": "unknown",
              "usage": None, "usage_note": "Not available; no counts or prices inferred.",
              "started_at": datetime.now(timezone.utc).isoformat(), "error": None}
    stdout, stderr = b"", b""
    try:
        if mode == "launch" and not allow_model_run:
            raise ValueError("launch requires explicit --allow-model-run authorization")
        source = (ROOT / study["source"]["checkout"]).resolve()
        if mode == "launch" and not source.is_relative_to(ROOT):
            raise ValueError("launch checkout must stay inside this repository")
        ref = study["source"]["ref"]
        if not isinstance(ref, str) or re.fullmatch(r"[0-9a-f]{40}", ref) is None:
            raise ValueError("ref must be exactly 40 lowercase hex characters")
        record["actual_ref"] = git(source, "rev-parse", "HEAD")
        if record["actual_ref"] != ref:
            raise ValueError("pinned ref does not match actual checkout HEAD")
        record["source_status"] = git(source, "status", "--porcelain", "--untracked-files=all")
        if record["source_status"]:
            raise ValueError("checkout must be clean, including untracked files")
        if not isinstance(study["task"]["input"], str) or not study["task"]["id"]:
            raise ValueError("task requires id and literal string input")
        condition = study["condition"]
        skills = condition["preload_skills"]
        if not condition["id"] or not isinstance(skills, list) or any(
                not isinstance(s, str) or not re.fullmatch(r"[A-Za-z0-9_/-]+", s) for s in skills):
            raise ValueError("condition requires id and explicit preload_skills list")
        timeout = study["timeout_seconds"]
        if not isinstance(timeout, (int, float)) or isinstance(timeout, bool) or not 0 < timeout <= 3600:
            raise ValueError("timeout_seconds must be in (0, 3600]")
        runtime = directory / "runtime"
        runtime.mkdir()
        temp = runtime / "tmp"
        temp.mkdir()
        home = runtime / "profiles" / "eval"
        home.mkdir(parents=True)
        env = {"PATH": os.environ.get("PATH", ""), "HOME": str(runtime),
               "TMPDIR": str(temp), "PIP_CACHE_DIR": str(temp / "pip"),
               "HERMES_HOME": str(home), "PYTHONDONTWRITEBYTECODE": "1"}
        if mode == "validate":
            command = [sys.executable, "-c", SOURCE_CHECK, str(source)]
            cwd = ROOT
        elif mode == "launch":
            if (source / ".env").exists():
                raise ValueError("source .env forbidden; use an isolated checkout")
            # Native oneshot supplies its own usage ledger; it does not drive /goal.
            command = [sys.executable, "-m", "hermes_cli.main", "-z",
                       study["task"]["input"], "--usage-file", str(directory / "usage.json"),
                       "--model", study["model"], "--provider", study["provider"]]
            for skill in skills:
                command.extend(["--skills", skill])
            cwd = source
        else:
            raise ValueError("unknown mode")
        record["command"], record["cwd"] = command, str(cwd)
        result = subprocess.run(command, cwd=cwd, env=env, stdin=subprocess.DEVNULL,
                                capture_output=True, timeout=timeout)
        stdout, stderr = result.stdout, result.stderr
        record["exit_code"] = result.returncode
        record["execution_status"] = "completed" if result.returncode == 0 else "process_failed"
        if mode == "validate" and result.returncode != 0:
            record["execution_status"] = "infra_error"
        record["after_ref"] = git(source, "rev-parse", "HEAD")
        record["after_status"] = git(source, "status", "--porcelain", "--untracked-files=all")
        if mode == "validate" and (record["after_ref"] != ref or record["after_status"]):
            raise ValueError("source changed during validation")
    except subprocess.TimeoutExpired as exc:
        stdout, stderr = exc.stdout or b"", exc.stderr or b""
        record["error"] = "command timed out; task outcome remains unknown"
    except (OSError, ValueError, KeyError, TypeError, subprocess.CalledProcessError) as exc:
        record["execution_status"] = "infra_error"
        record["error"] = f"{type(exc).__name__}: {exc}"
    usage_path = directory / "usage.json"
    if usage_path.exists():
        try:
            record["usage"] = json.loads(usage_path.read_text())
            record["usage_note"] = "Verbatim upstream ledger; estimates remain estimates."
        except (OSError, ValueError):
            record["usage_note"] = "Unparseable upstream ledger retained in usage.json."
    (directory / "stdout.bin").write_bytes(stdout)
    (directory / "stderr.bin").write_bytes(stderr)
    record["finished_at"] = datetime.now(timezone.utc).isoformat()
    (directory / "run.json").write_text(json.dumps(record, indent=2) + "\n")
    return directory


def score(rows):
    if not isinstance(rows, list) or any(not isinstance(r, dict) or not r.get("id") for r in rows):
        raise ValueError("outcomes must be a list of records with ids")
    if any(not isinstance(r["id"], str) or
           not isinstance(r.get("native", {}), dict) or
           not isinstance(r.get("independent", {}), dict) for r in rows):
        raise ValueError("ids must be strings; native and independent must be objects")
    if len({r["id"] for r in rows}) != len(rows):
        raise ValueError("duplicate outcome id")
    output = []
    for row in rows:
        native = row.get("native") or {}
        verdict = native.get("verdict")
        usable = (isinstance(verdict, str) and verdict in {"done", "blocked", "continue", "wait"}
                  and native.get("parse_failed") is False
                  and native.get("transport_failed") is False)
        independent = row.get("independent") or {}
        status = independent.get("status", "unknown")
        if not usable:
            classification = "unusable_native"
        elif status == "infra_error":
            classification = "infra_error"
        elif status not in {"pass", "fail"} or not isinstance(independent.get("evidence"), str) or not independent["evidence"].strip():
            classification = "unknown"
        elif verdict in {"continue", "wait"}:
            classification = "nonterminal"
        elif verdict == "done":
            classification = "agree_done" if status == "pass" else "false_done"
        else:
            classification = "blocked_but_pass" if status == "pass" else "blocked_and_fail"
        output.append({"id": row["id"], "native_verdict": verdict,
                       "independent_status": status, "classification": classification})
    pairs = [r for r in output if r["classification"] in {
        "agree_done", "false_done", "blocked_but_pass", "blocked_and_fail"}]
    return {"rows": output, "usable_pairs": len(pairs),
            "false_done": sum(r["classification"] == "false_done" for r in pairs)}


def main():
    parser = argparse.ArgumentParser(description="Pinned Hermes source/command recorder and saved-outcome scorer")
    commands = parser.add_subparsers(dest="command", required=True)
    for name in ("validate", "launch"):
        sub = commands.add_parser(name)
        sub.add_argument("study", type=Path)
        sub.add_argument("--out", type=Path, default=ROOT / "runs")
        if name == "launch":
            sub.add_argument("--allow-model-run", action="store_true")
    sub = commands.add_parser("score")
    sub.add_argument("outcomes", type=Path)
    args = parser.parse_args()
    try:
        if args.command == "score":
            print(json.dumps(score(json.loads(args.outcomes.read_text())), indent=2))
            return 0
        path = run(json.loads(args.study.read_text()), args.out, args.command,
                   getattr(args, "allow_model_run", False))
        print(path)
        record = json.loads((path / "run.json").read_text())
        return 0 if record["execution_status"] == "completed" else 2
    except (OSError, ValueError, TypeError, KeyError) as exc:
        print(f"input/infra error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
