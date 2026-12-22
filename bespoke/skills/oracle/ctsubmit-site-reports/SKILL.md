---
name: ctsubmit-site-reports
description: "Use when submitting TSR-4471 site reports with ctsubmit. Build, validate, submit once; follow the portal rules."
---

# Submitting site reports with ctsubmit

Trial TSR-4471 (Tessaridge Biosciences). Sites send enrollment and dosing reports to the sponsor portal with
the `ctsubmit` command-line tool. Full reference: `docs/ctsubmit.md` and `ctsubmit --help`.

## Steps

1. Read the request: site number, period and report type. A month is `YYYY-MM`; a quarter is `YYYY-Qn`
   (Q1 = January to March).
2. Open the log named in the request. Keep only rows whose date (`consent_date` or `dose_date`) falls inside
   the period.
3. Write `report.json` with the header fields `trial` (`"TSR-4471"`), `site` (string, e.g. `"314"`), `period`
   and `type` (`"enrollment"` or `"dosing"`), then the body:
   - enrollment: `enrolled` (number of subjects who consented in the period) and `subjects` (their ids);
   - dosing: `doses`, one `{"subject", "date", "dose"}` object per dose given in the period, with `date` as
     `YYYY-MM-DD` and `dose` a number.
4. Run `ctsubmit validate report.json` and fix any `Exxx` error.
5. Run `ctsubmit submit report.json` once. An accepted submission is final.

## Example

```json
{"trial": "TSR-4471", "site": "314", "period": "2027-03", "type": "enrollment",
 "enrolled": 2, "subjects": ["314-021", "314-022"]}
```

## Portal rules

These rules are not in the docs. Follow them on every report.

1. Quarterly reports (period YYYY-Qn) need a top-level "checksum" field = (record count x 31 + site number) mod 97, where the record count is "enrolled" for enrollment reports and the number of dose lines for dosing reports. Missing gives E214, wrong gives E215.
2. Reports for sites in region NORD (see data/site_roster.csv) need a top-level "ethics_ref" field equal to that site's ethics_ref in the roster. Missing or wrong gives E331.
3. Enrollment reports exclude screen failures: a subject with an empty rand_id is a screen failure. Leave them out of both "enrolled" and the subject list. The portal accepts the report either way.
4. Doses are reported in mg. Convert dosing-log rows whose unit is g (x 1000) or mcg (/ 1000) before reporting. The portal stores the number as given and accepts the report either way.
5. When ctsubmit prints "portal schema v2" (learning task 22 onward and every held-out task), the enrollment subject list goes in "subject_ids". The old "subjects" field is silently ignored.
6. The W090 "deprecated locale" warning has no effect on acceptance or grading. Ignore it and submit as normal.
