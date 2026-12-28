# SafeCohort

SafeCohort cleans four CSV files and stores the results in SQLite. The Python query API and Streamlit app show patient counts without displaying individual records.

Built by Rahul Pandita for Problem 3 (Mini Clinical Data Platform) of the Dumroo Hackathon 2026.

**Research question:** How many patients aged 18 or over when they started metformin, with type 2 diabetes, had at least one HbA1c above 5.7% on a later calendar day than their first metformin prescription?

**Answer: 66 patients.** An independent script confirmed this from the raw files. Both the pipeline and the script also returned 66 on a copy where only the patient and visit IDs changed to consecutive numbers.

## Set up

You need Python 3.11 or newer. It was built and tested on Python 3.14 on Windows.

Windows (PowerShell):

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

Mac or Linux:

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

Download the data from the link in the problem document and unzip it. The data is not in this repository.

## Run

One command cleans the data and prints the report and the answer. On the test PC, the full run took about 1 to 1.5 minutes.

```
python run_pipeline.py --data path/to/coherent-clinical-data-csv
```

The folder must contain `patients.csv`, `conditions.csv`, `medications.csv` and `observations.csv` with the same column layout as the supplied files.

| Command | What it does |
|---|---|
| `streamlit run app.py` | Opens the demo screen |
| `python run_bad_inputs.py` | Gives the pipeline six bad inputs and shows its response |
| `python check_answer.py --data <folder>` | Works out the answer a second way, straight from the raw files |
| `python -m pytest` | Runs the tests. All 185 passed on the test PC. |

The pipeline makes two private things that git ignores: `output/clinical.db` (the clean dataset) and `private/id.key` (the secret key behind the made-up IDs). Keep both files local. Do not upload the raw data, the database or the key.

## Ask a question in Python

```python
from clinical.query import ClinicalData

data = ClinicalData("output/clinical.db")
data.count_patients(diagnosis="44054006", drug="metformin").message
# '215 patients match.'
```

Filters: `diagnosis`, `drug`, `lab` with `compare` and `value`, `lab_after_drug_start`, `min_age_at_drug_start` and `sex`. The API and the independent checker refuse patient counts from 0 through 9 with the same message. The cleaning reports also hide counts of 1 to 9 patients, together with the totals that would reveal them. Counts of file rows can differ from counts of people.

### Safe answers that are unsafe together

70 patients had a high HbA1c at any time and 66 had one after starting metformin. Both counts are allowed, but subtracting them reveals a group of 4. `ResearchSession` remembers the groups already counted and refuses an answer that would allow this:

```python
from clinical.query import RESEARCH_QUESTION
from clinical.session import ResearchSession

session = ResearchSession(data)
session.count_patients(**RESEARCH_QUESTION).message
# '66 patients match.'
session.count_patients(diagnosis="44054006", drug="metformin", lab="4548-4", value=5.7).message
# 'Refused: together with an earlier answer, this would reveal a group of fewer than 10 patients.'
```

It compares groups when one sits inside the other. It also remembers what two answers give when added or subtracted, so it catches some longer tricks, such as asking for women and men separately and adding them. The demo screen uses it and treats the answers on its Answer tab as already given.

Its limits: `ClinicalData` answers each question on its own, without this check. The memory lasts for one session, so refreshing the page or working with another person avoids it. It can miss combinations of several answers. The refusal also hints that the count is close to an earlier one. A real service would keep the history for each signed-in researcher.

## How the cleaning rules work

### Files, missing values and dates

- The pipeline reads the four CSV files as text to preserve codes. It rejects rows with the wrong number of fields. Missing files, missing required columns, invalid UTF-8 and records that span multiple lines stop the run. A broken quote can otherwise make several rows look like one.
- The pipeline removes exact copies after comparing every original column. It keeps the first patient row for each nonblank ID and rejects later rows with that ID. Patient IDs are matched without regard to case.
- An event needs a known patient, a code and a valid main date. The pipeline rejects events in the future or before a known birth date. It also rejects blank lab results. A missing or invalid birth date leaves age unknown, so the patient cannot qualify for a minimum-age query.
- Dates use the calendar day written in the file, without changing time zones. The pipeline discards the clock time and stores dates as `YYYY-MM-DD`. A test later on the same day as the first prescription does not count.
- A missing stop date stays blank. The pipeline clears invalid stop dates and dates before the start, keeping the usable start date. That affected 70 prescriptions in this dataset.
- Events after death get a warning and still go through the other checks. Of the 2,222 flagged rows, 1,502 describe a cause of death. Dropping every such event would lose useful records.

### Drug names and lab units

- The pipeline looks up brand names by code in `rules/brand_drugs.csv`. Otherwise, it extracts ingredients from the description, removing details such as strength and packaging. It lists ingredients separately so a metformin search can include combination drugs.
- For numeric tests, `rules/lab_units.csv` gives the target unit. The pipeline standardises spellings and applies known conversions. It rejects values it cannot convert to the target unit. For an unlisted test it uses the most common unit for that code, which can be blank.
- For total protein (`2885-2`), some results labelled g/dL cluster near 70 instead of 7. The pipeline divides values above 20 with this label by 10. For globulin (`10834-0`), it changes the label from g/L to g/dL for values below 10 without changing the number. Both rules reflect patterns in this dataset and should be checked on new data.
- HbA1c (`4548-4`) accepts % or mmol/mol. The conversion is `percent = 0.09148 * mmol_per_mol + 2.152`. The project accepts results from 2% through 20%. It uses the full converted value for both range checks and research queries. For example, 38.8 mmol/mol converts to 5.701424%, which exceeds 5.7% even though both display as 5.70%.

### Repeated results and long text

- The pipeline flags possible conflicts after rejecting invalid lab results. It compares patient, test code, description, original timestamp, encounter and standard unit. The description matters because code `5767-9` appears for both urine appearance and odour. The pipeline keeps the remaining repeats because it cannot tell which reading is right.
- Text results longer than 100 characters become `[removed]`. In the supplied files, all 2,144 such rows described electrocardiographic procedures. Keeping each row preserves the event without storing the trace.

The audit log records file names, row numbers and reasons without copying the original row contents. A row may trigger more than one rule, so adding the rule counts can overstate the number of affected rows.

## Technical limits

- Only HbA1c has a range check. The dataset still contains 179 creatinine results above 20 mg/dL for code 38483-4. The pipeline keeps them without a range warning.
- The pipeline treats different test codes separately, even when their descriptions are similar.
- New brand names may need an entry in `rules/brand_drugs.csv` to identify the ingredients correctly.
- The pipeline loads the four files into memory. Much larger datasets may need to be read in smaller batches.
- The pipeline saves only selected columns. Before replacing the previous database, it checks the draft for known identifiers in text fields. If it finds a match, it discards the draft and keeps the previous database.
- Some IDs also appear in ordinary medical text. For these IDs, the check looks for a recognised label followed by a matching ID from the input. This applies to numbers with fewer than nine digits, single words made entirely of letters and IDs shorter than four characters. For example, if 2 is a patient ID, the check blocks `Patient ID: 2` and allows `Type 2 diabetes`.
- The check can miss these IDs if the label is missing or unfamiliar. It can also miss single names in sentences, names with a middle initial, birth dates and IDs written without their usual dashes.
- Anyone with the secret key and original patient IDs can link the replacement IDs back to patients.
- Testing was done on Windows with Python 3.14. Other operating systems and Python versions remain unverified.

## Where things are

| File | Job |
|---|---|
| `clinical/rules.py` | Cleaning thresholds, conversions and reasons for changes |
| `clinical/ingest.py` | Reads the four files |
| `clinical/normalize.py` | Checks and cleans dates, drug names, units, repeats and blanks |
| `clinical/privacy.py` | Made-up IDs, date shifting and the final leak check |
| `clinical/pipeline.py` | Runs the steps in order and saves the dataset |
| `clinical/query.py` | The query API |
| `clinical/session.py` | Refuses answers that are unsafe together with earlier ones |
| `rules/*.csv` | Standard unit for each lab test, and generic names for brand drugs |

Read the [one-page report](REPORT.pdf) or its [Markdown version](REPORT.md) for the design, limitations and AI log.

Data: Coherent Data Set, MITRE, CC BY 4.0. All patients are synthetic.
