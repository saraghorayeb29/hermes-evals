---
name: spreadsheet-manipulation
description: Use for scoped spreadsheet edits and verification.
---

# Spreadsheet manipulation

- Treat each request as a scoped transformation: inspect the workbook first, change only the stated cells or range, save to the requested output path, then reopen and verify the target value or formula.
- For `.xlsx` editing, use Python with `openpyxl`; load with `data_only=False` to preserve and inspect formulas. Edit the source workbook and save a separate output copy.
- For repeated independent blocks separated by fully blank rows, identify the block boundaries inside the requested range before editing; keep header rows and separators in place, sort only each block's data rows, and move complete row records together so associated values stay aligned. Confirm whether headers repeat per block and use the sheet's actual header/layout rather than treating header rows as sortable data.
- Before writing a formula, map each requested output cell to its actual input cells and row bounds; use the workbook's labels/layout to identify every requested instance, not just the first example. Do not copy a supplied formula blindly if its ranges conflict with the requested meaning. Inspect merged header cells: a primary header may appear only in the top-left cell of its merged range, so a per-column formula comparison against the raw header row will miss sibling columns; resolve merged headers to each column (or use a formula that forward-fills the last nonblank primary header) before matching alongside the secondary header.
- For two-level header lookups, constrain the column match using both the effective primary header and the secondary header, then use an independent row match for the record key. Keep lookup data ranges aligned to the same first and last data rows and columns; verify the result formula references the intended header levels.
- For conditional outputs based on numeric bands, encode each band with explicit inclusive/exclusive boundaries and a defined fallback; nest conditions in an order that prevents overlap, and adjust relative references for every requested row rather than copying the first-row formula unchanged. Use a numeric fallback such as 0 only when it matches the request or workbook convention; otherwise preserve the specified blank/error behavior.
- For conditional text outputs, encode each stated combination explicitly and provide a defined fallback (often an empty string) for unmatched combinations; use relative references appropriate to each target row rather than reusing the first example.
- When calculating a conditional maximum without `MAXIFS`, use `MAX(IF(criteria_range=criteria, value_range))` inside the requested conditional output formula; keep both ranges bounded to the data rows. This is an array expression: confirm the target Excel version supports dynamic arrays, or use the workbook-compatible array-entry mechanism rather than assuming a legacy formula will calculate as intended.
- Use explicit, appropriately bounded ranges that include all relevant data while excluding headers and summaries. For month criteria, check whether the month cell is a real Excel date or text, and use a formula compatible with that representation.
- Reopening verifies formula storage, not calculation. Do not claim a calculated result unless a cached result is available or the result is independently evaluated.
- Keep the report short: identify the target changed, output path, and verification performed.
