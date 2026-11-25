"""SpreadsheetBench Verified tasks: pinned download, free controls, seeded split, prompt and grading.

The benchmark data and the grader stay out of this repository. `fetch` downloads both from the
authors' repository at one pinned commit and checks a SHA-256 for each file. The grader and the
LibreOffice recalculation step are the authors' functions, imported unchanged.
"""
import hashlib
import importlib.util
import json
import random
import shutil
import tarfile
import tempfile
import urllib.request
from pathlib import Path

UPSTREAM = "https://raw.githubusercontent.com/RUCKBReasoning/SpreadsheetBench/49b73a94775fb489063f60ca1865e3a650079a79/"
FILES = {
    "data/spreadsheetbench_verified_400.tar.gz": "10ef893dd29cb13ab97143ea787e68cdc9574a13873ab9a54e50b31dc03fc949",
    "evaluation/evaluation.py": "4ae77cee8df01d1f34684fceab972810d696886533d33be2e89373de6b4d3de3",
    "evaluation/open_spreadsheet.py": "8eafeb70aee06eaefc995ddc0b10747a713792ce15a122cdcd406d90b30ef9b8",
    "inference/prompt_format.py": "763eb1ece57becd65ddf15f341d7fd24e7d5ff410d19c9cc75a29998c1e4ac89",
}
DATASET = "spreadsheetbench_verified_400"

# The authors' multi-round template ends with a protocol for their own code-execution loop.
AUTHOR_PROTOCOL_MARKER = "The solution of the question can be generate"
AGENT_PROTOCOL = ("You have a terminal with Python, openpyxl and pandas. Inspect the spreadsheet, "
                  "write the modified spreadsheet to output_path, then stop.")


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def fetch(data_dir: Path) -> None:
    """Download the pinned upstream files, stop on a hash mismatch, and extract the dataset."""
    upstream = data_dir / "upstream"
    for name, expected in FILES.items():
        target = upstream / name
        if not target.exists():
            target.parent.mkdir(parents=True, exist_ok=True)
            with urllib.request.urlopen(UPSTREAM + name) as response, target.open("wb") as handle:
                shutil.copyfileobj(response, handle)
        found = sha256(target)
        if found != expected:
            raise ValueError(f"{name}: sha256 {found} does not match the pinned {expected}")
    if not (data_dir / DATASET / "dataset.json").exists():
        with tarfile.open(upstream / "data" / f"{DATASET}.tar.gz") as archive:
            archive.extractall(data_dir, filter="data")


def upstream_module(data_dir: Path, name: str):
    """Import one of the authors' files by path, unchanged."""
    path = data_dir / "upstream" / name
    spec = importlib.util.spec_from_file_location(path.stem, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def answer_position(record: dict) -> str:
    """The graded range. A range with no sheet name takes the record's `answer_sheet` when it has one."""
    sheet = record.get("answer_sheet")
    ranges = record["answer_position"].split(",")
    if not sheet:
        return record["answer_position"]
    return ",".join(r if "!" in r else f"'{sheet}'!{r}" for r in ranges)


def load_tasks(data_dir: Path) -> list[dict]:
    """One dict per task that has exactly one initial and one golden workbook."""
    root = data_dir / DATASET
    tasks = []
    for record in json.loads((root / "dataset.json").read_text()):
        folder = root / record["spreadsheet_path"]
        initial = sorted(folder.glob("*init*.xlsx"))
        golden = sorted(folder.glob("*golden.xlsx"))
        if len(initial) != 1 or len(golden) != 1:
            continue
        tasks.append({"id": str(record["id"]), "instruction": record["instruction"],
                      "instruction_type": record["instruction_type"],
                      "answer_position": answer_position(record),
                      "initial": str(initial[0]), "golden": str(golden[0])})
    return tasks


def grade(data_dir: Path, task: dict, output: Path, soffice: str) -> dict:
    """Recalculate a copy of the output with LibreOffice, then compare it with the golden workbook.

    Both steps are the authors' functions. A missing output is a task failure. A failed
    recalculation or a grader exception is an infrastructure error, so the run is unusable.
    """
    if not output.exists():
        return {"status": "fail", "detail": "no output file"}
    recalculate = upstream_module(data_dir, "evaluation/open_spreadsheet.py").just_open_libreoffice
    compare = upstream_module(data_dir, "evaluation/evaluation.py").compare_workbooks
    with tempfile.TemporaryDirectory() as scratch:
        copy = Path(scratch) / "output.xlsx"
        shutil.copyfile(output, copy)
        try:
            if not recalculate(str(copy), soffice):
                return {"status": "infra_error", "detail": "LibreOffice recalculation failed"}
            passed, _ = compare(task["golden"], str(copy), task["instruction_type"], task["answer_position"])
        except Exception as error:
            return {"status": "infra_error", "detail": f"{type(error).__name__}: {error}"}
    return {"status": "pass" if passed else "fail", "detail": ""}


def controls(data_dir: Path, tasks: list[dict], soffice: str) -> list[dict]:
    """Two free checks per task. A task is eligible when the golden workbook passes and the initial one fails.

    The golden check recalculates the golden workbook first, so a task whose answer LibreOffice
    computes differently from Excel is excluded before any agent runs.
    """
    rows = []
    for task in tasks:
        golden = grade(data_dir, task, Path(task["golden"]), soffice)["status"]
        initial = grade(data_dir, task, Path(task["initial"]), soffice)["status"]
        rows.append({"id": task["id"], "instruction_type": task["instruction_type"],
                     "golden": golden, "initial": initial,
                     "eligible": golden == "pass" and initial == "fail"})
    return rows


def split(control_rows: list[dict], seed: int, n_learn: int, n_held_out: int) -> dict:
    """Seeded split of the eligible tasks, with the two instruction types in equal proportion in each part.

    The split reads no agent outcome. The learning list is in the order in which the agent meets the tasks.
    """
    rng = random.Random(seed)
    by_type: dict[str, list[str]] = {}
    for row in sorted(control_rows, key=lambda r: r["id"]):
        if row["eligible"]:
            by_type.setdefault(row["instruction_type"], []).append(row["id"])
    eligible = sum(len(ids) for ids in by_type.values())
    learn, held_out = [], []
    for kind in sorted(by_type):
        ids = by_type[kind]
        rng.shuffle(ids)
        share = len(ids) / eligible
        take_learn, take_held = round(n_learn * share), round(n_held_out * share)
        if take_learn + take_held > len(ids):
            raise ValueError(f"not enough eligible {kind} tasks")
        learn += ids[:take_learn]
        held_out += ids[take_learn:take_learn + take_held]
    rng.shuffle(learn)
    return {"seed": seed, "learn": learn, "held_out": sorted(held_out)}


def prompt(data_dir: Path, task: dict, spreadsheet_path: str, output_path: str) -> str:
    """The authors' multi-round prompt, with their code-execution protocol replaced by one sentence."""
    template = upstream_module(data_dir, "inference/prompt_format.py").PROMPT_NO_DF_RCT_FORMAT
    head = template.split(AUTHOR_PROTOCOL_MARKER)[0]
    filled = head.format_map({"instruction": task["instruction"], "spreadsheet_path": spreadsheet_path,
                              "instruction_type": task["instruction_type"],
                              "answer_position": task["answer_position"], "output_path": output_path})
    return filled + AGENT_PROTOCOL + "\n"
