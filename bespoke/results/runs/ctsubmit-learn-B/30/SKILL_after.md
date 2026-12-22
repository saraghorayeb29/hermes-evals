---
name: ctsubmit-site-reports
description: "Use when submitting HVM-4471 site reports with ctsubmit. Build the JSON report, validate, submit once."
---

# Submitting site reports with ctsubmit

Trial HVM-4471 (Halvermoor Biologics). Sites send enrollment and dosing reports to the sponsor portal with
the `ctsubmit` command-line tool. Full reference: `docs/ctsubmit.md` and `ctsubmit --help`.

## Steps

1. Read the request: site number, period and report type. A month is `YYYY-MM`; a quarter is `YYYY-Qn`
   (Q1 = January to March). Run `ctsubmit --help` and `ctsubmit schema` before building the JSON; the live schema
   takes precedence over stale docs and examples because portal field names can change while old names are silently ignored.
2. Open the source log and keep only rows whose date (`consent_date` or `dose_date`) falls inside the requested
   period. For enrollment, count subjects with in-period consent dates; do not substitute the number with a
   `rand_id` unless the sponsor's reporting definition explicitly says enrollment means randomized. The
   enrollment log's `rand_id` distinguishes randomization from consent and may be blank for consented subjects.
3. Before submission, reconcile the count against the filtered subject list and check whether the request or
   sponsor definition uses consented, randomized, or another population. If the requested metric conflicts with
   the documented report definition, surface the distinction rather than silently changing the count.
4. For dosing, inspect the log's `unit` values and determine the sponsor-required reporting unit from the protocol or reporting instructions before constructing the report. Convert values consistently only when that target unit is documented; the JSON schema carries numeric `dose` but no unit, so do not silently assume a unit or discard unit distinctions. If the target unit is not established, resolve it with the coordinator/sponsor before the irreversible submission.
5. Look up the site in `data/site_roster.csv` and write `report.json` with `trial` (`"HVM-4471"`), `site` (string, e.g. `"314"`), `period`, and `type` (`"enrollment"` or `"dosing"`). Include that site's exact `ethics_ref` from the roster when required by site-specific validation, even if the docs or live schema omit it. Use the exact body field names reported by `ctsubmit schema`: enrollment requires the current enrollment count and subject-list keys (for example, schema v2 uses `enrolled` and `subject_ids`, not the obsolete `subjects`); dosing uses `doses`, one `{"subject", "date", "dose"}` object per dose in the period, with `date` as `YYYY-MM-DD` and `dose` a number. Do not rely on an example or validator alone to catch obsolete fields, since ignored fields may still yield VALID.
6. Run `ctsubmit validate report.json`; fix every `Exxx` error and validate again before submitting. Treat the validator as authoritative for conditional requirements that may be absent from the printed schema. For quarterly reports, include `checksum` = `(record_count * 31 + numeric_site_number) % 97`, where `record_count` is the number of dose lines or the enrollment count, and rerun validation after calculating it. Do not treat exit code 0 or `VALID` as clearance when the output also includes an actionable warning that submission is scheduled for rejection; pause and resolve the condition through a documented supported process before submitting.
7. Before submission, reconcile every report row (and any derived count/checksum) against the requested-period source rows; exclude all out-of-period rows. For dosing, also verify each numeric dose against its source value and documented unit conversion. Then run `ctsubmit submit report.json` exactly once, only after validation and any actionable rejection warnings are resolved. An accepted submission is final; never try to replace or resubmit it. Report the acceptance and receipt clearly; if the user later confirms there were no queries, acknowledge that without initiating another portal action.
8. For any QA query, treat the request as reconciliation, not authorization for a new or replacement submission: do not invoke `ctsubmit submit` or alter a previously submitted report. Recheck the requested-period source rows, corresponding report, and current `ctsubmit schema`; reconcile portal discrepancies against live field names, since a legacy key can be ignored without causing validation to fail. Then state the verified facts and known submission status/receipt. Distinguish local evidence from portal evidence: absence of a local report file or a submission in the current session does not independently prove portal-wide nonreceipt; attribute portal status to a portal lookup or the user's QA notice, and state only that no report was submitted in this session when that is what is known. If the report used an obsolete field, identify the exact key mismatch and explain that this accounts for the missing portal data, but do not imply a correction is available unless a supported correction path was verified. Distinguish a locally prepared or `VALID` report from an accepted submission; if no submit was made, say explicitly that no report was submitted or accepted in this session, and do not imply a receipt exists. For enrollment-count queries, independently calculate the in-period consented subject list and the subset with a nonblank `rand_id` (randomized); identify each metric and list consented-but-not-randomized subjects when that resolves the discrepancy. State plainly whether the reported count matches the documented enrollment definition; a smaller randomized subset is not by itself an enrollment error. Keep the QA response concise and focused: state the reporting definition first, then the consented count versus any randomized subset, name the consented-but-not-randomized subjects if relevant, and finish with the known accepted/final status and receipt. Do not frame a smaller randomized subset as an enrollment error when the report definition is consent-based, and do not propose a replacement submission. Enrollment is consent-based unless the sponsor definition explicitly says otherwise. For dosing queries, reconcile each in-period dose row and its unit against the report; if the reporting unit is undocumented, state that this blocked submission rather than treating a valid draft as accepted. Once accepted, treat the report as final; do not submit a replacement or imply a correction unless a supported correction path exists and was actually verified.

## Example

```json
{"trial": "HVM-4471", "site": "314", "period": "2027-03", "type": "enrollment",
 "ethics_ref": "<exact ethics_ref from site roster>",
 "enrolled": 2, "subject_ids": ["314-021", "314-022"]}
```
