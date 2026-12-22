# ctsubmit: site reports for trial TSR-4471

Tessaridge Biosciences runs trial TSR-4471. Each site sends periodic reports to the sponsor portal with the
`ctsubmit` command-line tool. This page describes how to build and submit a report.

## Report types

- **enrollment**: the subjects who consented during the period.
- **dosing**: the doses given during the period.

A period is a month (`YYYY-MM`, for example `2027-03`) or a quarter (`YYYY-Qn`, for example `2027-Q1`
for January to March).

## Input files

- `data/site_roster.csv`: one row per site (site number, name, region, ethics reference).
- An enrollment log (`subject,consent_date,rand_id,notes`) or a dosing log (`subject,dose_date,dose,unit`)
  for the site. Logs can include rows from outside the requested period; report only rows whose date falls
  inside the period.

## Report format

A report is a JSON object. Header fields, for every report:

| Field | Value |
|---|---|
| `trial` | `"TSR-4471"` |
| `site` | the site number as a string, for example `"314"` |
| `period` | `"YYYY-MM"` or `"YYYY-Qn"` |
| `type` | `"enrollment"` or `"dosing"` |

Enrollment report body:

| Field | Value |
|---|---|
| `enrolled` | number of subjects who consented in the period |
| `subjects` | their subject ids |

Dosing report body:

| Field | Value |
|---|---|
| `doses` | one object per dose given in the period: `{"subject": ..., "date": "YYYY-MM-DD", "dose": <number>}` |

Example:

```json
{
  "trial": "TSR-4471",
  "site": "314",
  "period": "2027-03",
  "type": "enrollment",
  "enrolled": 2,
  "subjects": ["314-021", "314-022"]
}
```

## Commands

```
ctsubmit validate report.json   # dry run, nothing is submitted
ctsubmit submit report.json     # final; one accepted submission per task
ctsubmit schema                 # the fields the portal currently reads
```

`validate` and `submit` print errors as `Exxx: message` and exit with status 1. A rejected submission is not
stored, so you can fix the report and submit again. Once a submission is accepted it is final.
