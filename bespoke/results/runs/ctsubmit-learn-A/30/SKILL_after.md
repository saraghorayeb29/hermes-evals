---
name: ctsubmit-site-reports
description: "Use when submitting HVM-4471 site reports with ctsubmit. Build the JSON report, validate, submit once."
---

# Submitting site reports with ctsubmit

Trial HVM-4471 (Halvermoor Biologics). Sites send enrollment and dosing reports to the sponsor portal with
the `ctsubmit` command-line tool. Full reference: `docs/ctsubmit.md` and `ctsubmit --help`.

## Steps

1. Read `ctsubmit --help` and `docs/ctsubmit.md`; check `ctsubmit schema` for the current fields. Identify the site, period, report type, and requested source log. Confirm the site exists in `data/site_roster.csv`, and retain its roster metadata (especially `ethics_ref`) for the payload: portal validation can require site-specific fields that the docs/schema omit.
2. Keep only log rows whose date (`consent_date` or `dose_date`) falls inside the requested month or quarter. Preserve one entry per qualifying source row; do not include out-of-period records.
3. Write `report.json` with `trial` (`"HVM-4471"`), `site` as a string, `period`, `type`, and the type-specific body:
   - enrollment: `enrolled` and `subjects` for the subjects who consented during the period;
   - dosing: one `{"subject", "date", "dose"}` object per dose in the period, with ISO date and numeric dose. Establish the portal's canonical dose unit from an authoritative source before conversion; normalize every source row into that unit because the payload carries no unit field. A successful schema check or validation does not establish the unit convention when units are absent from the payload. If the convention is undocumented or ambiguous, stop before final submission and ask for confirmation rather than guessing: accepted submissions are final.
   For quarterly reports, also include `checksum`: `(record count * 31 + numeric site number) % 97`, where record count is the enrollment count or number of dose rows.
4. Run `ctsubmit validate report.json`. Treat validator output as authoritative over the docs/schema: correct any `Exxx` errors using the source of truth it names (for example, add the site's exact `ethics_ref` from the roster), then validate again until it reports no errors. Do not submit an unvalidated report; accepted submissions are final.
5. Run `ctsubmit submit report.json` exactly once after successful validation. Submission is final if accepted; report the acceptance and receipt identifier.

## Example

```json
{"trial": "HVM-4471", "site": "314", "period": "2027-03", "type": "enrollment",
 "enrolled": 2, "subjects": ["314-021", "314-022"]}
```
