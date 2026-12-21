---
name: spreadsheet-manipulation
description: Use for scoped spreadsheet edits and verification.
---

# Spreadsheet manipulation

- Treat each request as a scoped transformation: inspect the workbook first, change only the stated cells or range, save to the requested output path, then reopen and verify the target value or formula.
- For `.xlsx` editing, use Python with `openpyxl`; load with `data_only=False` to preserve and inspect formulas. Edit the source workbook and save a separate output copy.
- Before writing a formula, map the instruction to the actual worksheet columns and row bounds. Do not copy a supplied formula blindly if its sum-range or criteria range conflicts with the requested meaning.
- When calculating a conditional maximum without `MAXIFS`, use `MAX(IF(criteria_range=criteria, value_range))` inside the requested conditional output formula; keep both ranges bounded to the data rows. This is an array expression: confirm the target Excel version supports dynamic arrays, or use the workbook-compatible array-entry mechanism rather than assuming a legacy formula will calculate as intended.
- Use explicit, appropriately bounded ranges that include all relevant data while excluding headers and summaries. For month criteria, check whether the month cell is a real Excel date or text, and use a formula compatible with that representation.
- Reopening verifies formula storage, not calculation. Do not claim a calculated result unless a cached result is available or the result is independently evaluated.
- Keep the report short: identify the target changed, output path, and verification performed.
