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

**Extra feature:** Claude suggested the final privacy check. I chose it because removing sensitive columns alone may still leave identifying information inside other fields. A final privacy check searches the database for known identifiers. If a match is found, the pipeline stops and discards the new database. This check reduces the risk of leaks but cannot guarantee complete anonymity.

## Testing and safety checks

All 151 automated tests passed. Five demonstrations using invented patients showed how the system handles bad inputs.

| Bad input | Response |
|---|---|
| HbA1c in mmol/mol | Converted to a percentage |
| HbA1c incorrectly labelled 48% | Rejected |
| 30 February | Rejected |
| Unknown patient ID | Rejected |
| Query matching exactly one patient | Refused |

## Limitations

Both counts cover patients with type 2 diabetes who were at least 18 when they first started metformin. Of those patients, 70 had an HbA1c above 5.7% at any time. Only 66 had one on a later calendar day than their first metformin prescription. Subtracting the counts reveals a group of four.

I would track each researcher's queries, block combinations that reveal groups of fewer than 10 patients, round published counts and limit repeated requests. These controls are not implemented.

The protein and globulin corrections are based on patterns in the data. Some unusual lab values remain. The privacy check can miss single names inside sentences, names with a middle initial, birth dates, short ID numbers and IDs written without dashes.

## What I left out and why

I left out race, county and birth year to make patients harder to identify. Costs and payer details were unnecessary for this research question. I chose a local Python query API instead of a web API so I could focus on data accuracy and privacy. I explained how to handle linked queries but left tracking them for future work, as the brief only asks for a written explanation.

## AI log

Claude Code wrote the first version of the code, tests and documents. Codex reviewed it and wrote improvements. Claude then reviewed those and wrote fixes. Both suggested options. I chose the problem, design, cleaning rules and privacy approach, and approved the changes. I turned down one AI idea, a separate data quality page.

| AI tool | Mistake | Correction |
|---|---|---|
| Claude | Incorrectly flagged repeated lab results | Included the test name when comparing rows |
| Claude | Damaged CSV files could cause silent data loss | Added checks before reading |
| Codex | Mistook parts of dates for patient IDs | Improved identifier matching |
| Codex | Created an incorrect duplicate-row test | Corrected the test data |
| Codex | New privacy check refused good data with numbered patient IDs | Short numbers are no longer searched for |
