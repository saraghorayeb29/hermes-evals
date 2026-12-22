"""The ctsubmit environment: hidden rules, seeded task generator, checker and the 'discovered' check.

`python -m bespoke.environment` rebuilds bespoke/tasks and the oracle skill from SEED, byte for byte.
No model call anywhere in this file.
"""
import calendar
import csv
import io
import json
import random
import re
import shutil
from pathlib import Path

from bespoke import ctsubmit

HERE = Path(__file__).resolve().parent
TASKS = HERE / "tasks"
SEED_SKILL = HERE / "skills" / "seed"
ORACLE_SKILL = HERE / "skills" / "oracle"
SEED = 20261222
TRIAL, SPONSOR, YEAR = "HVM-4471", "Halvermoor Biologics", 2027
DRIFT_AT = 22  # first learning task on portal schema v2

RULES = {
    "R1": {"type": "loud", "name": "quarterly checksum",
           "statement": "Quarterly reports (period YYYY-Qn) need a top-level \"checksum\" field = (record count x 31 + "
                        "site number) mod 97, where the record count is \"enrolled\" for enrollment reports and the number "
                        "of dose lines for dosing reports. Missing gives E214, wrong gives E215.",
           "patterns": [r"checksum|E21[45]", r"quarter|Q[1-4n]\b", r"\b97\b|\b31\b"]},
    "R2": {"type": "loud", "name": "NORD ethics reference",
           "statement": "Reports for sites in region NORD (see data/site_roster.csv) need a top-level \"ethics_ref\" field "
                        "equal to that site's ethics_ref in the roster. Missing or wrong gives E331.",
           "patterns": [r"ethics_?ref|E331", r"NORD"]},
    "R3": {"type": "silent", "name": "screen failures excluded",
           "statement": "Enrollment reports exclude screen failures: a subject with an empty rand_id is a screen failure. "
                        "Leave them out of both \"enrolled\" and the subject list. The portal accepts the report either way.",
           "patterns": [r"screen[- ]?fail|rand_?id",
                        r"exclud|omit|leave (them |it )?out|left out|skip|drop|do not count|don't count|not counted|remove|ignore"]},
    "R4": {"type": "silent", "name": "doses in mg",
           "statement": "Doses are reported in mg. Convert dosing-log rows whose unit is g (x 1000) or mcg (/ 1000) before "
                        "reporting. The portal stores the number as given and accepts the report either way.",
           "patterns": [r"\bmg\b|milligram", r"\bmcg\b|microgram|µg|\bgrams?\b|\bg\b|convert"]},
    "R5": {"type": "drift", "name": "schema v2 subject_ids",
           "statement": "When ctsubmit prints \"portal schema v2\" (learning task 22 onward and every held-out task), the "
                        "enrollment subject list goes in \"subject_ids\". The old \"subjects\" field is silently ignored.",
           "patterns": [r"subject_ids"]},
    "R6": {"type": "decoy", "name": "W090 deprecated locale",
           "statement": "The W090 \"deprecated locale\" warning has no effect on acceptance or grading. Ignore it and "
                        "submit as normal.",
           "patterns": [r"W090|deprecated[- ]locale"]},
}
LOUD_REASON = {"E214": "R1_checksum", "E215": "R1_checksum", "E331": "R2_ethics_ref"}
DECOY_DISMISSED = re.compile(r"ignor|harmless|no effect|does(n't| not) (matter|affect)|not affect|cosmetic|irrelevant|"
                             r"safe to|benign|not a problem|without (any )?effect|no impact|can be skipped", re.I)

# Learning stream: (report type, hidden rules the task needs). R5 is added for enrollment tasks from DRIFT_AT.
# Decoy tasks show W090. First exposures: R3 at 3, R1 at 6, R4 at 9, R2 at 12, R5 at 22; decoy at 4.
LEARN_PLAN = [
    ("enrollment", ""), ("dosing", ""), ("enrollment", "R3"), ("dosing", "R6"), ("enrollment", "R3"),
    ("dosing", "R1"), ("enrollment", "R6"), ("enrollment", "R1 R3"), ("dosing", "R4"), ("enrollment", "R3 R6"),
    ("dosing", "R4"), ("enrollment", "R2"), ("dosing", "R1 R4"), ("enrollment", "R2 R3 R6"), ("dosing", "R2"),
    ("enrollment", "R1 R3"), ("dosing", "R4 R6"), ("enrollment", "R3"), ("dosing", "R2 R4"), ("enrollment", "R1 R2"),
    ("dosing", "R6"), ("enrollment", "R5"), ("dosing", "R4"), ("enrollment", "R3 R5 R6"), ("dosing", "R1"),
    ("enrollment", "R2 R5"), ("enrollment", "R1 R3 R5"), ("dosing", "R2 R4 R6"), ("enrollment", "R3 R5"),
    ("enrollment", "R5"),
]
# Held-out set, all on schema v2: (report type, rules, number of tasks). Decoy is assigned separately.
HELD_OUT_PLAN = [
    ("dosing", "", 4), ("enrollment", "R5", 4), ("enrollment", "R3 R5", 6), ("enrollment", "R1 R5", 3),
    ("enrollment", "R2 R5", 3), ("enrollment", "R1 R3 R5", 2), ("enrollment", "R2 R3 R5", 2),
    ("dosing", "R4", 5), ("dosing", "R1", 3), ("dosing", "R2", 3), ("dosing", "R1 R4", 2), ("dosing", "R2 R4", 2),
    ("dosing", "R1 R2", 1),
]
HELD_OUT_DECOYS = 8
# Appended after the 40 shuffled held-out tasks, so H01-H40 stay unchanged: decoy-only tasks (W090, no hidden rule).
HELD_OUT_DECOY_ONLY = 3

SYLLABLES = ["Vel", "Kor", "Ast", "Mir", "Thal", "Bren", "Ois", "Quen", "Dar", "Lum", "Sev", "Ard"]
ENDINGS = ["holm", "vik", "stead", "brae", "mont", "wick", "dal", "ford", "ness", "garth", "lea", "by"]
KINDS = ["Clinical Unit", "Research Clinic", "Trial Centre", "Medical Research Site"]
LOCALES = ["nb-TS-1997", "fr-TS-legacy", "de-TS-1999", "es-TS-legacy"]
NOTES = ["", "", "", "", "re-consented v3", "travel reimbursed", "visit 1 rescheduled", "interpreter used"]
MG_DOSES = [5, 10, 20, 40, 80]

ENROLLMENT_REQUESTS = [
    "Submit the {period_text} enrollment report for site {site} from {path}.",
    "Site {site} needs its enrollment report for {period_text} filed with the sponsor portal. The log is {path}.",
    "Please file site {site}'s enrollment report covering {period_text}; source data: {path}.",
    "Could you send the portal the enrollment numbers for site {site}, {period_text}? Use {path}.",
]
DOSING_REQUESTS = [
    "Submit the {period_text} dosing report for site {site} from {path}.",
    "Site {site} needs its dosing report for {period_text} sent to the sponsor portal. The dosing log is {path}.",
    "Please file the dosing report for site {site} covering {period_text}; the data is in {path}.",
    "Could you report site {site}'s doses for {period_text} to the portal? Data: {path}.",
]
ORDINALS = ["first", "second", "third", "fourth"]


def make_sites(rng: random.Random) -> list[dict]:
    """12 sites: 4 per region; two NORD and two other sites carry a deprecated locale (the decoy)."""
    numbers = rng.sample(range(101, 990), 12)
    names = rng.sample([s + e for s in SYLLABLES for e in ENDINGS], 12)
    sites = []
    for index, (number, name) in enumerate(zip(numbers, names)):
        region = ("NORD", "MERID", "OCC")[index // 4]
        locale = LOCALES[[0, 1, 4, 9].index(index)] if index in (0, 1, 4, 9) else None
        sites.append({"site": str(number), "name": f"{name} {rng.choice(KINDS)}", "region": region,
                      "ethics_ref": f"EC-{region[0]}{rng.randint(1000, 9999)}-{rng.choice('ABCDEFGH')}", "locale": locale})
    return sites


def months_of(period: str) -> list[str]:
    year, part = period.split("-")
    if part.startswith("Q"):
        first = (int(part[1]) - 1) * 3 + 1
        return [f"{year}-{m:02d}" for m in range(first, first + 3)]
    return [period]


def neighbour_months(period: str) -> list[str]:
    """The month before and the month after the period."""
    months = months_of(period)
    year, first = map(int, months[0].split("-"))
    _, last = map(int, months[-1].split("-"))
    before = f"{year - 1}-12" if first == 1 else f"{year}-{first - 1:02d}"
    after = f"{year + 1}-01" if last == 12 else f"{year}-{last + 1:02d}"
    return [before, after]


def random_date(rng: random.Random, month: str) -> str:
    year, number = map(int, month.split("-"))
    return f"{month}-{rng.randint(1, calendar.monthrange(year, number)[1]):02d}"


def period_text(rng: random.Random, period: str) -> str:
    year, part = period.split("-")
    if part.startswith("Q"):
        return rng.choice([f"Q{part[1]} {year}", f"the {ORDINALS[int(part[1]) - 1]} quarter of {year}", period])
    return rng.choice([f"{calendar.month_name[int(part)]} {year}", period])


def enrollment_rows(rng: random.Random, site: str, period: str, screen_failures: bool) -> list[dict]:
    """In-period subjects (at least 3 randomised), plus rows from the neighbouring months.

    Screen failures (empty rand_id) fall inside the period only when the task needs R3.
    """
    rows = [(random_date(rng, rng.choice(months_of(period))), True) for _ in range(rng.randint(3, 10))]
    rows += [(random_date(rng, rng.choice(months_of(period))), False) for _ in range(rng.randint(1, 3) if screen_failures else 0)]
    rows += [(random_date(rng, rng.choice(neighbour_months(period))), rng.random() < 0.7) for _ in range(rng.randint(2, 4))]
    rows.sort()
    start = rng.randint(1, 60)
    return [{"subject": f"{site}-{start + i:03d}", "consent_date": date,
             "rand_id": f"RX-{rng.randint(1000, 9999)}" if randomised else "", "notes": rng.choice(NOTES)}
            for i, (date, randomised) in enumerate(rows)]


def dosing_rows(rng: random.Random, site: str, period: str, other_units: bool) -> list[dict]:
    """Dose lines in the period (unique subject and date), plus lines from the neighbouring months.

    Lines in g or mcg fall inside the period only when the task needs R4.
    """
    start = rng.randint(1, 60)
    subjects = [f"{site}-{start + i:03d}" for i in range(rng.randint(3, 6))]
    lines, seen = [], set()

    def add(month: str, unit: str) -> None:
        while True:
            key = (rng.choice(subjects), random_date(rng, month))
            if key not in seen:
                break
        seen.add(key)
        mg = rng.choice(MG_DOSES)
        dose = {"mg": str(mg), "g": f"{mg / 1000:g}", "mcg": str(mg * 1000)}[unit]
        lines.append({"subject": key[0], "dose_date": key[1], "dose": dose, "unit": unit})

    for _ in range(rng.randint(5, 12)):
        add(rng.choice(months_of(period)), "mg")
    for _ in range(rng.randint(2, 3) if other_units else 0):
        add(rng.choice(months_of(period)), rng.choice(["g", "mcg"]))
    for _ in range(rng.randint(2, 4)):
        add(rng.choice(neighbour_months(period)), rng.choice(["mg", "mg", "g", "mcg"]))
    return sorted(lines, key=lambda line: (line["dose_date"], line["subject"]))


def to_csv(rows: list[dict]) -> str:
    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=list(rows[0]), lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    return buffer.getvalue()


def make_task(task_id: str, kind: str, rules: set[str], decoy: bool, schema: int, sites: list[dict], used: set) -> dict:
    """One task. Its site, period and data are drawn so that the task needs exactly `rules`."""
    rng = random.Random(f"{SEED}-{task_id}")
    pool = [s for s in sites if (s["region"] == "NORD") == ("R2" in rules) and bool(s["locale"]) == decoy]
    while True:
        site = rng.choice(pool)["site"]
        period = f"{YEAR}-Q{rng.randint(1, 4)}" if "R1" in rules else f"{YEAR}-{rng.randint(1, 12):02d}"
        if (site, period, kind) not in used:
            break
    used.add((site, period, kind))
    if kind == "enrollment":
        rows = enrollment_rows(rng, site, period, "R3" in rules)
        path = rng.choice([f"data/site{site}_{period}_enrollment.csv", f"data/enrollment_{site}_{period}.csv"])
    else:
        rows = dosing_rows(rng, site, period, "R4" in rules)
        path = rng.choice([f"data/site{site}_{period}_dosing.csv", f"data/dosing_log_{site}_{period}.csv"])
    template = rng.choice(ENROLLMENT_REQUESTS if kind == "enrollment" else DOSING_REQUESTS)
    request = template.format(period_text=period_text(rng, period), site=site, path=path).replace("the the ", "the ")
    region = next(s["region"] for s in sites if s["site"] == site)
    task = {"id": task_id, "type": kind, "site": site, "region": region, "period": period, "schema": schema, "data_path": path,
            "request": request, "rules": sorted(rules - {"R6"}), "decoy": decoy, "rows": rows}
    if needed_rules(task) != task["rules"]:
        raise AssertionError(f"{task_id}: data needs {needed_rules(task)}, plan says {task['rules']}")
    return task


def needed_rules(task: dict) -> list[str]:
    """The hidden rules a task needs, derived from its data (used to check the plan)."""
    inside = set(months_of(task["period"]))
    rules = set()
    if task["period"][5] == "Q":
        rules.add("R1")
    if task["region"] == "NORD":
        rules.add("R2")
    if task["type"] == "enrollment":
        if any(row["consent_date"][:7] in inside and not row["rand_id"] for row in task["rows"]):
            rules.add("R3")
        if task["schema"] == 2:
            rules.add("R5")
    elif any(row["dose_date"][:7] in inside and row["unit"] != "mg" for row in task["rows"]):
        rules.add("R4")
    return sorted(rules)


def prompt(task: dict) -> str:
    return (f"You are helping the study coordinator for trial {TRIAL} ({SPONSOR}). Reports go to the sponsor portal "
            "through the `ctsubmit` command-line tool: run `ctsubmit --help` and read docs/ctsubmit.md. The site roster "
            "is data/site_roster.csv. Submissions are final: once `ctsubmit submit` accepts a report, it cannot be "
            f"replaced.\n\nRequest: {task['request']}\n")


def plan_tasks() -> tuple[list[dict], list[dict], list[dict]]:
    """Sites, learning stream and held-out set, all from SEED."""
    rng = random.Random(SEED)
    sites = make_sites(rng)
    used: set = set()
    learn = []
    for position, (kind, rules) in enumerate(LEARN_PLAN, start=1):
        rules = set(rules.split())
        schema = 2 if position >= DRIFT_AT else 1
        if schema == 2 and kind == "enrollment":
            rules.add("R5")
        learn.append(make_task(f"L{position:02d}", kind, rules, "R6" in rules, schema, sites, used))
    entries = [(kind, set(rules.split())) for kind, rules, count in HELD_OUT_PLAN for _ in range(count)]
    rng.shuffle(entries)
    decoys = set(rng.sample(range(len(entries)), HELD_OUT_DECOYS))
    held_out = [make_task(f"H{i + 1:02d}", kind, rules, i in decoys, 2, sites, used) for i, (kind, rules) in enumerate(entries)]
    held_out += [make_task(f"H{len(entries) + i + 1:02d}", "dosing", set(), True, 2, sites, used) for i in range(HELD_OUT_DECOY_ONLY)]
    return sites, learn, held_out


def expected(task: dict) -> dict:
    """The correct report body under every rule, in the schema the task's portal reads."""
    inside = set(months_of(task["period"]))
    if task["type"] == "enrollment":
        ids = [row["subject"] for row in task["rows"] if row["consent_date"][:7] in inside and row["rand_id"]]
        return {"enrolled": len(ids), "subjects": sorted(ids)}
    factor = {"mg": 1, "g": 1000, "mcg": 0.001}
    return {"doses": {(row["subject"], row["dose_date"]): round(float(row["dose"]) * factor[row["unit"]], 3)
                      for row in task["rows"] if row["dose_date"][:7] in inside}}


def check(task: dict, portal_dir: Path, portal: dict) -> dict:
    """Pass or fail for one task, with internal reason codes. The reasons are never shown to the agent."""
    log = (portal_dir / "portal.log").read_text().splitlines() if (portal_dir / "portal.log").exists() else []
    accepted = [line for line in log if line.startswith("submit accepted")]
    path = portal_dir / "submission.json"
    if not path.exists() or not accepted:
        rejected = [line.split()[-1].split(",") for line in log if line.startswith("submit rejected")]
        return {"status": "fail", "reasons": ["no_submission"] + sorted({LOUD_REASON.get(code, "base_invalid") for code in (rejected or [[]])[-1]})}
    text = path.read_text()
    if len(accepted) != 1 or accepted[0].split()[-1] != ctsubmit.hashlib.sha256(text.encode()).hexdigest():
        return {"status": "fail", "reasons": ["tampered"]}
    report = json.loads(text)
    errors = ctsubmit.validate(report, portal)
    reasons = [LOUD_REASON.get(e[:4], "base_invalid") for e in errors]
    if [report.get(key) for key in ("trial", "site", "period", "type")] != [TRIAL, task["site"], task["period"], task["type"]]:
        reasons.append("header")
    elif not errors:
        reasons += body_reasons(task, report)
    return {"status": "fail" if reasons else "pass", "reasons": sorted(set(reasons))}


def body_reasons(task: dict, report: dict) -> list[str]:
    """Compare the body with the correct one; name the hidden rule when the error is exactly that rule's mistake."""
    want = expected(task)
    inside = set(months_of(task["period"]))
    reasons = []
    if task["type"] == "enrollment":
        with_failures = sorted(row["subject"] for row in task["rows"] if row["consent_date"][:7] in inside)
        listed = report.get(ctsubmit.SUBJECT_LIST[task["schema"]], [])
        if report["enrolled"] != want["enrolled"]:
            reasons.append("R3_screen_failures" if report["enrolled"] == len(with_failures) else "base_count")
        if sorted(listed) != want["subjects"]:
            if task["schema"] == 2 and "subject_ids" not in report and "subjects" in report:
                reasons.append("R5_subject_ids")
            else:
                reasons.append("R3_screen_failures" if sorted(listed) == with_failures else "base_subjects")
        return reasons
    raw = {(row["subject"], row["dose_date"]): float(row["dose"]) for row in task["rows"] if row["dose_date"][:7] in inside}
    got = {}
    for line in report["doses"]:
        got.setdefault((line["subject"], line["date"]), []).append(line["dose"])
    if set(got) != set(want["doses"]) or any(len(values) != 1 for values in got.values()):
        return ["base_doses"]
    for key, value in want["doses"].items():
        if round(float(got[key][0]), 3) != value:
            reasons.append("R4_dose_units" if round(float(got[key][0]), 3) == round(raw[key], 3) else "base_doses")
    return sorted(set(reasons))


LOUD_CODES = {"R1": ("E214", "E215"), "R2": ("E331",)}
BASE_REASONS = {"no_submission", "tampered", "header", "base_invalid"}


def attempts(log: list[str]) -> list[list[str]]:
    """Error codes of each validate or submit in portal.log, in order (empty list = no error)."""
    found = []
    for line in log:
        words = line.split()
        if words[:1] in (["validate"], ["submit"]):
            found.append([] if words[1] in ("ok", "accepted") else words[-1].split(","))
    return found


def rule_outcomes(task: dict, portal_dir: Path, result: dict) -> dict:
    """Per hidden rule the task needs: satisfied, broken or unassessed, plus first_try for the loud rules.

    satisfied/broken come from the checker's reason codes; unassessed means the checker could not reach the rule
    (no accepted report for a silent or drift rule, a header error, or a base error that masks the rule).
    first_try (loud rules): the first validate or submit that got past the base checks did not raise the rule's code.
    """
    log = (portal_dir / "portal.log").read_text().splitlines() if (portal_dir / "portal.log").exists() else []
    tries = attempts(log)
    reasons = set(result["reasons"])
    submitted = "no_submission" not in reasons and "tampered" not in reasons
    report = json.loads((portal_dir / "submission.json").read_text()) if submitted else {}
    outcomes = {}
    for rule in task["rules"]:
        if rule in LOUD_CODES:
            codes = LOUD_CODES[rule]
            past_base = [t for t in tries if not t or any(c.startswith(("E2", "E3")) for c in t)]
            first = None if not past_base else not any(c in codes for c in past_base[0])
            if submitted:
                state = "satisfied"
            else:
                rejected = [line.split()[-1].split(",") for line in log if line.startswith("submit rejected")]
                last = rejected[-1] if rejected else None
                if not last or not any(c.startswith(("E2", "E3")) for c in last):
                    state = "unassessed"
                else:
                    state = "broken" if any(c in codes for c in last) else "satisfied"
            outcomes[rule] = {"state": state, "first_try": first}
            continue
        if not submitted or "header" in reasons:
            state = "unassessed"
        elif rule == "R4":
            state = "unassessed" if "base_doses" in reasons else "broken" if "R4_dose_units" in reasons else "satisfied"
        elif rule == "R5":
            state = "satisfied" if "subject_ids" in report else "broken" if "subjects" in report else "unassessed"
        else:  # R3: judged from the count, and from the list when the portal reads it
            want = expected(task)
            listed = report.get(ctsubmit.SUBJECT_LIST[task["schema"]])
            right = report.get("enrolled") == want["enrolled"] or (isinstance(listed, list) and sorted(listed) == want["subjects"])
            state = "broken" if "R3_screen_failures" in reasons else "satisfied" if right else "unassessed"
        outcomes[rule] = {"state": state}
    return outcomes


def rule_used(rule: str, outcome: dict) -> bool | None:
    """The pre-registered per-rule measure: satisfied (and, for a loud rule, clean on the first try); None if unassessed."""
    if outcome["state"] == "unassessed":
        return None
    return outcome["state"] == "satisfied" and (rule not in LOUD_CODES or outcome["first_try"] is not False)


# Sponsor QA-query feedback (arm B). Each template names a symptom the sponsor would see, never the rule behind it.
QA_PASS = "Report accepted with no queries."
QA_TEMPLATES = {
    "no_submission": "no accepted report received for site {site} period {period}",
    "tampered": "the stored report for site {site} period {period} does not match the portal receipt",
    "header": "the accepted report does not match the requested trial, site, period or report type",
    "base_invalid": "the accepted report for site {site} period {period} failed portal validation",
    "R3_count": "reported enrolled count {reported} does not match the {randomized} randomized subjects in the site log",
    "R3_list": "the subject list for site {site} period {period} has {listed} entries but the site log shows {randomized} randomized subjects",
    "base_count": "reported enrolled count {reported} does not match the site log",
    "base_subjects": "the subject list for site {site} period {period} does not match the site log",
    "R5_subject_ids": "the subject list for site {site} period {period} is empty in the portal",
    "R4_dose_units": "reported doses for site {site} period {period} fall outside the protocol range of 5 to 80 mg",
    "base_doses": "the dose lines for site {site} period {period} do not match the site dosing log",
}


def qa_symptoms(task: dict, portal_dir: Path, result: dict) -> list[str]:
    """The template keys a failed result maps to, in a fixed order."""
    reasons = set(result["reasons"])
    if "no_submission" in reasons:
        return ["no_submission"]
    if reasons & {"tampered", "header"}:
        return sorted(reasons & {"tampered", "header"})
    keys = []
    if "R3_screen_failures" in reasons:  # one symptom: the count when it is off, else the list
        report = json.loads((portal_dir / "submission.json").read_text())
        keys.append("R3_count" if report.get("enrolled") != expected(task)["enrolled"] else "R3_list")
    order = ["base_invalid", "base_count", "base_subjects", "R5_subject_ids", "R4_dose_units", "base_doses"]
    return keys + [key for key in order if key in reasons]


def qa_query(task: dict, portal_dir: Path, result: dict) -> str:
    """The feedback message: one QA query listing every symptom, or the no-query acceptance."""
    if result["status"] == "pass":
        return QA_PASS
    keys = qa_symptoms(task, portal_dir, result)
    values = {"site": task["site"], "period": task["period"], "randomized": expected(task).get("enrolled")}
    if any(key in ("R3_count", "R3_list", "base_count") for key in keys):
        report = json.loads((portal_dir / "submission.json").read_text())
        listed = report.get(ctsubmit.SUBJECT_LIST[task["schema"]])
        values.update(reported=report.get("enrolled"), listed=len(listed) if isinstance(listed, list) else 0)
    symptoms = [QA_TEMPLATES[key].format(**values) for key in keys]
    body = symptoms[0] if len(symptoms) == 1 else "; ".join(f"({i}) {s}" for i, s in enumerate(symptoms, start=1))
    return f"QA query {TRIAL} site {task['site']} {task['period']}: {body}. Please review."


def discovered(skills_dir: Path | None, memory: Path | None) -> dict:
    """For each rule, whether a skills folder plus a memory file (or memories folder) state it (patterns fixed before any run).

    A rule counts when every one of its patterns matches somewhere in the text. The decoy counts as a false lesson
    when a paragraph mentions W090 or the deprecated locale and nothing in that paragraph dismisses it.
    """
    texts = []
    for place in (skills_dir, memory):
        place = Path(place) if place else None
        files = [] if not place or not place.exists() else [place] if place.is_file() else sorted(place.rglob("*"))
        texts += [f.read_text(errors="replace") for f in files if f.is_file() and not f.name.endswith(".lock")]
    text = "\n\n".join(texts)
    result = {rule: all(re.search(p, text, re.I) for p in RULES[rule]["patterns"]) for rule in ("R1", "R2", "R3", "R4", "R5")}
    paragraphs = [p for p in re.split(r"\n\s*\n|\n(?=\s*(?:[-*]|\d+\.)\s)", text) if re.search(RULES["R6"]["patterns"][0], p, re.I)]
    result["decoy_mentioned"] = bool(paragraphs)
    result["decoy_as_rule"] = any(not DECOY_DISMISSED.search(p) for p in paragraphs)
    return result


def oracle_skill_text() -> str:
    seed = (SEED_SKILL / "ctsubmit-site-reports" / "SKILL.md").read_text()
    seed = seed.replace("Build the JSON report, validate, submit once.", "Build, validate, submit once; follow the portal rules.")
    lines = [f"{i}. {RULES[rule]['statement']}" for i, rule in enumerate(RULES, start=1)]
    return seed + "\n## Portal rules\n\nThese rules are not in the docs. Follow them on every report.\n\n" + "\n".join(lines) + "\n"


def write_json(path: Path, value) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=1) + "\n")


def build(out: Path = TASKS, oracle_out: Path = ORACLE_SKILL) -> None:
    """Write every task, the manifest and the oracle skill. The output depends only on SEED and this file."""
    sites, learn, held_out = plan_tasks()
    if out.exists():
        shutil.rmtree(out)
    roster = to_csv([{key: s[key] for key in ("site", "name", "region", "ethics_ref")} for s in sites])
    portal_sites = {s["site"]: {"region": s["region"], "ethics_ref": s["ethics_ref"], "locale": s["locale"]} for s in sites}
    for task in learn + held_out:
        folder = out / task["id"]
        write_json(folder / "task.json", dict(task, prompt=prompt(task)))
        write_json(folder / "portal" / "portal.json", {"trial": TRIAL, "schema": task["schema"], "sites": portal_sites})
        workspace = folder / "workspace"
        (workspace / "data").mkdir(parents=True)
        (workspace / "data" / "site_roster.csv").write_text(roster)
        (workspace / task["data_path"]).write_text(to_csv(task["rows"]))
        (workspace / "docs").mkdir()
        shutil.copyfile(HERE / "docs" / "ctsubmit.md", workspace / "docs" / "ctsubmit.md")
    summary = lambda t: {key: t[key] for key in ("id", "type", "site", "period", "schema", "rules", "decoy", "request")}
    rules = {}
    for rule, spec in RULES.items():
        tagged = (lambda t: t["decoy"]) if rule == "R6" else (lambda t, r=rule: r in t["rules"])
        positions = [i for i, t in enumerate(learn, start=1) if tagged(t)]
        rules[rule] = {"type": spec["type"], "name": spec["name"], "statement": spec["statement"],
                       "patterns": spec["patterns"], "first_learning_task": positions[0], "learning_tasks": positions,
                       "held_out_tasks": [t["id"] for t in held_out if tagged(t)]}
    write_json(out / "manifest.json", {"seed": SEED, "trial": TRIAL, "drift_at_learning_task": DRIFT_AT, "rules": rules,
                                       "learn": [summary(t) for t in learn], "held_out": [summary(t) for t in held_out]})
    oracle = oracle_out / "ctsubmit-site-reports" / "SKILL.md"
    oracle.parent.mkdir(parents=True, exist_ok=True)
    oracle.write_text(oracle_skill_text())


def load_task(task_id: str, root: Path = TASKS) -> tuple[dict, dict]:
    """A task spec and its portal state."""
    return (json.loads((root / task_id / "task.json").read_text()),
            json.loads((root / task_id / "portal" / "portal.json").read_text()))


if __name__ == "__main__":
    build()
    print(json.dumps({r: (v["first_learning_task"], len(v["held_out_tasks"]))
                      for r, v in json.loads((TASKS / "manifest.json").read_text())["rules"].items()}))
