# SafeCohort - Mini Clinical Data Platform

Rahul Pandita | Dumroo Hackathon 2026

**66 patients** had an HbA1c above 5.7% on a later calendar day than their first metformin prescription. All 215 patients who started metformin had type 2 diabetes and were at least 18 when they started. An independent Python script confirmed the same answer directly from the raw CSV files.

## Design and data cleaning

Python and pandas clean four CSV files and store the results in SQLite. The pipeline records the file, row number and reason for each rejected or removed row. It stops if the number of input rows does not equal the sum of rows kept, rejected and removed.

| Issue | Rows | Action |
|---|---:|---|
| Duplicate lab records | 1,249 | Removed |
| Incorrect protein units | 12,773 | Corrected values |
| Incorrect globulin units | 12,773 | Corrected labels |
| Heart traces | 2,144 | Removed trace, kept row |
| Invalid prescription stop dates | 70 | Cleared stop date |
| Conflicting lab results | 5,192 | Kept and flagged |
| Records after death | 2,222 | Kept and flagged |

## Privacy and safety

Names, addresses and original IDs are removed from the selected output fields. A secret key generates stable replacement IDs using HMAC. Each patient's dates move by the same random-looking shift of 1 to 365 days. Age is calculated before shifting, with ages 90 and above grouped together.

The query API refuses counts below 10, including zero.

**Safe answers that are unsafe together:** 70 patients had an HbA1c above 5.7% at any time, and 66 had one after starting metformin. Both counts are allowed, but subtracting them reveals a group of four. The demo remembers the groups it has counted and refuses the second answer. Claude suggested this feature. I chose it because the brief asks how to handle linked queries, and I wanted to show it working.

Claude suggested a final privacy check. I chose this extra feature because other fields can still contain IDs. The pipeline discards the draft if it finds a known identifier. For example, if 2 is a patient ID, it blocks "Patient ID: 2" and allows "Type 2 diabetes".

## Testing and safety checks

All 185 tests passed. Both the pipeline and the independent script returned 66 on the original data and on a copy with numbered patient and visit IDs. All six bad-input demos passed using invented patients.

| Bad input | Response |
|---|---|
| HbA1c in mmol/mol | Converted to a percentage |
| HbA1c incorrectly labelled 48% | Rejected |
| 30 February | Rejected |
| Unknown patient ID | Rejected |
| Query matching exactly one patient | Refused |
| Two allowed counts that differ by one patient | Second answer refused |

## Limitations

The linked-query check covers one session. Refreshing the page, sharing answers with another person or combining many answers can avoid it. In a real service I would keep each signed-in researcher's history, round published counts, limit repeated requests and have a person review unusual patterns.

Protein and globulin corrections rely on patterns in this data. Some unusual lab values remain. The privacy check can miss short IDs without a recognised label, names in sentences, birth dates and IDs written without dashes. It cannot guarantee anonymity.

## What I left out and why

I left out race, county and birth year to make patients harder to identify. Costs and payer details were unnecessary for this research question. I chose a local Python query API instead of a web API so I could focus on data accuracy and privacy. I left out logins, so query history is not saved between sessions.

## AI log

Claude Code wrote the first version of the code, tests and documents. Codex reviewed and improved them. Claude fixed several issues. Codex then added checks and tests for labelled IDs. Claude added the linked-query check and restyled the screen. Both suggested options. I chose the problem, design, cleaning rules and privacy approach, and approved the changes. I turned down one AI idea, a separate data quality page.

| AI tool | Mistake | Correction |
|---|---|---|
| Claude | Incorrectly flagged repeated lab results | Included the test name when comparing rows |
| Claude | Damaged CSV files could cause silent data loss | Added checks before reading |
| Codex | Mistook parts of dates for patient IDs | Improved identifier matching |
| Codex | Created an incorrect duplicate-row test | Corrected the test data |
| Codex | Blocked valid records with numbered patient IDs | Checked short numbers only after ID labels |
