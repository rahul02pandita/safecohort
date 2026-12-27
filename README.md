# SafeCohort

Messy patient files go in. One clean, private dataset comes out. Researchers can count patients, but never see one.

Built by Rahul Pandita for Problem 3 (Mini Clinical Data Platform) of the Dumroo Hackathon 2026.

**Research question:** How many patients aged 18 or over when they started metformin, with type 2 diabetes, had at least one HbA1c above 5.7% after their first metformin date?

**Answer: 66 patients.** A second script that shares no code with the pipeline gets the same number from the raw files.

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

One command cleans the data and prints the report and the answer. It takes about one minute on the hackathon files.

```
python run_pipeline.py --data path/to/coherent-clinical-data-csv
```

It works on any folder with the same four files. Then try:

| Command | What it does |
|---|---|
| `streamlit run app.py` | Opens the demo screen |
| `python run_bad_inputs.py` | Gives the pipeline five bad inputs and shows its response |
| `python check_answer.py --data <folder>` | Works out the answer a second way, straight from the raw files |
| `python -m pytest` | Runs the tests |

The pipeline makes two private things that git ignores: `output/clinical.db` (the clean dataset) and `private/id.key` (the secret key behind the made-up IDs). Never share the key.

## Ask a question in Python

```python
from clinical.query import ClinicalData

data = ClinicalData("output/clinical.db")
data.count_patients(diagnosis="44054006", drug="metformin").message
# '215 patients match.'
```

Filters: `diagnosis`, `drug`, `lab` with `compare` and `value`, `lab_after_drug_start`, `min_age_at_drug_start` and `sex`. Any count under 10 is refused.

## Where things are

| File | Job |
|---|---|
| `clinical/rules.py` | Every cleaning rule and reason, in one place |
| `clinical/ingest.py` | Reads the four files |
| `clinical/normalize.py` | Checks and cleans dates, drug names, units, repeats and blanks |
| `clinical/privacy.py` | Made-up IDs, date shifting and the final leak check |
| `clinical/pipeline.py` | Runs the steps in order and saves the dataset |
| `clinical/query.py` | The query API |
| `rules/*.csv` | Standard unit for each lab test, and generic names for brand drugs |

The design, its limits and the AI log are in [REPORT.md](REPORT.md).

Data: Coherent Data Set, MITRE, CC BY 4.0. All patients are synthetic.
