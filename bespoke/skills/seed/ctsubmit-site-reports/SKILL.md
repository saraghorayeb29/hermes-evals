---
name: ctsubmit-site-reports
description: "Use when submitting TSR-4471 site reports with ctsubmit. Build the JSON report, validate, submit once."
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
