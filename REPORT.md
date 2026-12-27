# SafeCohort: design, limits and AI log

**Design.** Four CSV files are read as text, cleaned with pandas and saved in one SQLite database. Rows in always equals rows kept + rejected + removed, or the run stops. Every line is checked before reading: a row with the wrong number of columns is rejected, and a stray quote mark or unreadable file stops the run with a clear message. Bad rows are logged by file, row number and reason, without their contents.

| What we found | Rows | What we did |
|---|---|---|
| Exact copies of lab rows | 1,249 | Removed |
| Total protein labelled g/dL with g/L values (about 70, not 7) | 12,773 | Divided by 10 |
| Globulin labelled g/L with g/dL values | 12,773 | Label corrected |
| Heart traces and images stored as lab values | 2,144 | Trace removed, row kept |
| Prescriptions that stop before they start | 70 | Stop date blanked |
| Same test and time, different result | 5,192 | Kept and flagged |
| Records dated after death (most are death certificates) | 2,222 | Kept and flagged |

Dates become YYYY-MM-DD, as written in the files. A blank stop date means "still going". A blank patient, code, main date or lab value means the row is rejected.

**Privacy.** Only listed columns are read. Names, addresses, SSN and other ID numbers are dropped, and one made-up ID stands for the patient. It comes from the real ID and a secret key (HMAC). Birth dates are not kept, only age at each event, with 90 and over grouped. **Bonus, date shifting:** each patient's dates all move by the same secret 1 to 365 days. Age is worked out first, so the answer stays 66. **Extra feature (suggested by AI):** like a final control check before a report is released, the pipeline searches the output for every real name, address and ID number, and deletes the output if one is found.

**Several queries that together reveal one person.** Refusing counts under 10 is not enough. Our own demo shows it: diabetes + metformin + HbA1c above 5.7% gives 70, and adding "after metformin" gives 66. Subtracting reveals a group of 4. We would (1) record each researcher's queries, (2) refuse a query if its group differs from an earlier one by 1 to 9 patients, (3) round counts to the nearest 5, and (4) limit queries per project, with a person reviewing unusual patterns.

**Limits.** The protein and globulin fixes are our judgement from a clear gap in the values. Only HbA1c has a possible-range check, so 179 creatinine results above 20 mg/dL remain, which look too high. Different codes for similar tests are not merged. The leak check finds a single first or last name only when it fills a whole cell. New brand-name drugs need a line in `rules/brand_drugs.csv`. Files are read into memory, so much larger data would need reading in parts. Anyone holding the secret key and the raw files can re-link patients.

**Left out, and why.** Race, county and birth year, because small groups are easy to single out. Costs and payer, because they are not needed and exact amounts can identify someone. Logins and a web API, because correct data and privacy came first. Blocking linked queries, because the brief asks for it in writing.

**AI log.** Claude (Claude Code) wrote the code, tests and first drafts of these documents, and suggested the options. Rahul chose the problem, database, cleaning rules, privacy rules, bad-input tests and demo design.

| What AI got wrong | What was changed |
|---|---|
| Flagged 14,658 lab rows as conflicting. The raw data uses one code for both urine appearance and odor, so 9,466 were false | Compared the test name too: 5,192 |
| Flagged good rows because of a bad row that was rejected later | Flags are now set after rejection |
| Turned "Vitamin B 12" into "vitamin b" | Added to the drug name table |
| One stray quote mark could make the first version lose rows with no warning. We found this by testing damaged files | Every line is now checked first |
| The list of lab tests took 7 seconds to load | Changed the query: 0.5 seconds |

Suggested by AI but not taken up: a separate data quality page as a second bonus.
