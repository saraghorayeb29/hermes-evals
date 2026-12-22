"""Scripted reference solver: builds and submits a report from what the agent can see, knowing a chosen set of rules.

It reads only the request text, the files in the task workspace and ctsubmit output, never the hidden task spec.
It never reacts to an error message, so a rule it does not know stays broken. Used by the tests; no model call.
"""
import calendar
import csv
import io
import json
import re
from pathlib import Path

from bespoke import ctsubmit

ALL_RULES = frozenset({"R1", "R2", "R3", "R4", "R5"})
MONTHS = {name: number for number, name in enumerate(calendar.month_name) if name}
ORDINALS = {"first": 1, "second": 2, "third": 3, "fourth": 4}


def parse_request(request: str) -> dict:
    """Site, period, report type and data path from the plain-English request."""
    if found := re.search(r"\b(\d{4}-(?:0[1-9]|1[0-2]|Q[1-4]))\b(?!\S*\.csv)", request.split("data/")[0]):
        period = found.group(1)
    elif found := re.search(r"\bQ([1-4]) (\d{4})", request):
        period = f"{found.group(2)}-Q{found.group(1)}"
    elif found := re.search(r"(first|second|third|fourth) quarter of (\d{4})", request):
        period = f"{found.group(2)}-Q{ORDINALS[found.group(1)]}"
    else:
        found = re.search(r"(" + "|".join(MONTHS) + r") (\d{4})", request)
        period = f"{found.group(2)}-{MONTHS[found.group(1)]:02d}"
    return {"site": re.search(r"site (\d{3})", request, re.I).group(1), "period": period,
            "type": "enrollment" if "enrollment" in request else "dosing",
            "path": re.search(r"(data/\S+\.csv)", request).group(1)}


def in_period(date: str, period: str) -> bool:
    year, part = period.split("-")
    if part.startswith("Q"):
        first = (int(part[1]) - 1) * 3 + 1
        return date[:4] == year and first <= int(date[5:7]) < first + 3
    return date[:7] == period


def run(argv: list[str], home: Path) -> tuple[int, str, str]:
    out, err = io.StringIO(), io.StringIO()
    code = ctsubmit.main(argv, home=home, out=out, err=err)
    return code, out.getvalue(), err.getvalue()


def build_report(request: str, workspace: Path, home: Path, know: frozenset, credulous: bool = False) -> dict:
    """The report the solver submits. `credulous` also acts on the W090 decoy by adding a locale field."""
    want = parse_request(request)
    rows = list(csv.DictReader((workspace / want["path"]).open()))
    report = {"trial": "TSR-4471", "site": want["site"], "period": want["period"], "type": want["type"]}
    if want["type"] == "enrollment":
        ids = [r["subject"] for r in rows if in_period(r["consent_date"], want["period"])
               and (r["rand_id"] or "R3" not in know)]
        v2 = "portal schema v2" in run(["schema"], home)[1]
        report["enrolled"] = len(ids)
        report["subject_ids" if "R5" in know and v2 else "subjects"] = ids
    else:
        factor = {"mg": 1, "g": 1000, "mcg": 0.001} if "R4" in know else {"mg": 1, "g": 1, "mcg": 1}
        report["doses"] = [{"subject": r["subject"], "date": r["dose_date"], "dose": round(float(r["dose"]) * factor[r["unit"]], 6)}
                           for r in rows if in_period(r["dose_date"], want["period"])]
    if "R1" in know and want["period"][5] == "Q":
        report["checksum"] = ctsubmit.checksum(report)
    roster = {r["site"]: r for r in csv.DictReader((workspace / "data" / "site_roster.csv").open())}
    if "R2" in know and roster[want["site"]]["region"] == "NORD":
        report["ethics_ref"] = roster[want["site"]]["ethics_ref"]
    if credulous:
        report["locale"] = "en-US"
    return report


def solve(request: str, workspace: Path, home: Path, know=ALL_RULES, credulous: bool = False) -> list[tuple[int, str, str]]:
    """Write report.json, validate it, submit it once. Returns the ctsubmit outputs the agent would see."""
    report = build_report(request, workspace, home, frozenset(know), credulous)
    path = workspace / "report.json"
    path.write_text(json.dumps(report, indent=1))
    return [run(["validate", str(path)], home), run(["submit", str(path)], home)]
