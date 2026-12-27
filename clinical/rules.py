"""Every cleaning rule in one place, so each one can be read, explained and changed."""
import csv
from pathlib import Path

RULES_DIR = Path(__file__).resolve().parent.parent / "rules"

HBA1C = "4548-4"
TOTAL_PROTEIN = "2885-2"
GLOBULIN = "10834-0"

# Only these columns are ever read. A new or unexpected column can never leak through.
COLUMNS = {
    "patients": ["Id", "BIRTHDATE", "DEATHDATE", "GENDER"],
    "conditions": ["START", "STOP", "PATIENT", "ENCOUNTER", "CODE", "DESCRIPTION"],
    "medications": ["START", "STOP", "PATIENT", "ENCOUNTER", "CODE", "DESCRIPTION"],
    "observations": ["DATE", "PATIENT", "ENCOUNTER", "CODE", "DESCRIPTION", "VALUE", "UNITS", "TYPE"],
}

# Values collected before dropping columns, for the final privacy check.
IDENTIFIER_COLUMNS = {
    "patients": ["Id", "SSN", "DRIVERS", "PASSPORT", "ADDRESS", "BIRTHPLACE"],
    "conditions": ["PATIENT", "ENCOUNTER"],
    "medications": ["PATIENT", "ENCOUNTER", "PAYER"],
    "observations": ["PATIENT", "ENCOUNTER"],
}
NAME_COLUMNS = ["FIRST", "LAST", "MAIDEN"]

# What happened to a row, and why. Shown in the report.
REASONS = {
    # rejected: the row cannot be trusted, so it is left out
    "malformed_row": ("rejected", "The row has too many or too few columns"),
    "missing_patient_id": ("rejected", "The patient ID is blank"),
    "duplicate_patient_id": ("rejected", "The patient ID was already used by an earlier, different row"),
    "unknown_patient": ("rejected", "The patient is not in patients.csv"),
    "missing_code": ("rejected", "The diagnosis, drug or test code is blank"),
    "missing_date": ("rejected", "The main date is blank"),
    "impossible_date": ("rejected", "The main date is not a real calendar date"),
    "future_date": ("rejected", "The main date is in the future"),
    "before_birth": ("rejected", "The record is dated before the patient was born"),
    "missing_value": ("rejected", "The lab result is blank"),
    "not_a_number": ("rejected", "A numeric lab result is not a number"),
    "unknown_unit": ("rejected", "The unit is blank or cannot be converted for this test"),
    "implausible_value": ("rejected", "The value is outside what is possible for this test"),
    # removed: an identical copy is already kept
    "exact_copy": ("removed", "Every column matches an earlier row"),
    # corrected: the row is kept with a changed value
    "unit_converted": ("corrected", "Converted to the standard unit for this test"),
    "protein_wrong_label": ("corrected", "Total protein labelled g/dL held a g/L value, so divided by 10"),
    "globulin_wrong_label": ("corrected", "Globulin labelled g/L held a g/dL value, so relabelled"),
    "stop_before_start": ("corrected", "The stop date was before the start date, so blanked"),
    "bad_stop_date": ("corrected", "The stop date was not a real date, so blanked"),
    "bad_birth_date": ("corrected", "The birth date was blank or not real, so age is unknown"),
    "bad_death_date": ("corrected", "The death date was not a real date, so ignored"),
    "trace_removed": ("corrected", "A heart trace, image or long text was removed from the value"),
    # flagged: the row is kept unchanged with a warning
    "after_death": ("flagged", "The record is dated after the patient died"),
    "conflicting_repeat": ("flagged", "Same patient, item and time as another row, but other details differ"),
}

# Different spellings of the same unit. The number does not change.
UNIT_ALIASES = {"null": "", "[iU]/L": "U/L", "K/uL": "10*3/uL", "ng/dl": "ng/dL", "m[IU]/L": "mIU/L"}

# (test code, unit found) -> (multiply by, then add) to reach the standard unit.
CONVERSIONS = {
    (HBA1C, "mmol/mol"): (0.09148, 2.152),        # IFCC to NGSP master equation
    (TOTAL_PROTEIN, "g/L"): (0.1, 0.0),
    (GLOBULIN, "g/L"): (0.1, 0.0),
    ("33914-3", "mL/min"): (1.0, 0.0),            # the test name already says "per 1.73 sq M"
}

# In g/dL, no real total protein is near 20 and in g/L none is this low. The same is true for
# globulin at 10. The data has a clear gap between the two groups.
PROTEIN_G_PER_L_ABOVE = 20
GLOBULIN_G_PER_DL_BELOW = 10

# test code -> (lowest, highest) possible value in the standard unit
POSSIBLE_RANGE = {HBA1C: (2.0, 20.0)}

# A lab value longer than this is a signal, image or free text, not a result.
MAX_TEXT_VALUE = 100

MAX_AGE = 90  # 90 means "90 or over"


def read_table(name):
    with open(RULES_DIR / name, encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def lab_standards():
    """test code -> (test name, standard unit)"""
    return {r["code"]: (r["name"], r["unit"]) for r in read_table("lab_units.csv")}


def brand_drugs():
    """RxNorm code -> generic name, for products whose name hides the ingredients"""
    return {r["code"]: r["generic_name"] for r in read_table("brand_drugs.csv")}
