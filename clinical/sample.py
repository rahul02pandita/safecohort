"""A tiny made-up data folder, and the bad inputs we use to try to break the pipeline.
SAMPLE DATA: every person, ID and result here is invented."""
import csv
from pathlib import Path

HEADERS = {
    "patients": ["Id", "BIRTHDATE", "DEATHDATE", "SSN", "DRIVERS", "PASSPORT", "FIRST", "LAST", "MAIDEN",
                 "GENDER", "BIRTHPLACE", "ADDRESS", "CITY", "ZIP"],
    "conditions": ["START", "STOP", "PATIENT", "ENCOUNTER", "CODE", "DESCRIPTION"],
    "medications": ["START", "STOP", "PATIENT", "PAYER", "ENCOUNTER", "CODE", "DESCRIPTION", "TOTALCOST"],
    "observations": ["DATE", "PATIENT", "ENCOUNTER", "CODE", "DESCRIPTION", "VALUE", "UNITS", "TYPE"],
}
METFORMIN = ("860975", "24 HR Metformin hydrochloride 500 MG Extended Release Oral Tablet")


def patient(n, birth="1960-05-10", sex="F", death=""):
    return [f"sample-patient-{n:04d}", birth, death, f"999-00-{n:04d}", f"S9990{n:04d}", f"X9990{n:04d}X",
            f"Samplefirst{n}", f"Samplelast{n}", "", sex, "Sampletown  Samplestate  US",
            f"{n} Sample Street", "Sampletown", "00000"]


def diagnosis(n, start="2010-01-01", code="44054006", name="Diabetes"):
    return [start, "", f"sample-patient-{n:04d}", f"sample-visit-{n:04d}", code, name]


def prescription(n, start="2015-03-01T09:00:00Z", stop="", drug=METFORMIN):
    return [start, stop, f"sample-patient-{n:04d}", "sample-payer", f"sample-visit-{n:04d}", *drug, "10.00"]


def hba1c(n, date="2016-03-01T09:00:00Z", value="6.5", unit="%"):
    return [date, f"sample-patient-{n:04d}", f"sample-visit-{n:04d}", "4548-4",
            "Hemoglobin A1c/Hemoglobin.total in Blood", value, unit, "numeric"]


def healthy_folder(matching=12):
    """`matching` patients who all fit the research question. Alternating sex."""
    people = range(1, matching + 1)
    return {
        "patients": [patient(n, sex="FM"[n % 2]) for n in people],
        "conditions": [diagnosis(n) for n in people],
        "medications": [prescription(n) for n in people],
        "observations": [hba1c(n) for n in people],
    }


def write_folder(folder, tables):
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    for name, rows in tables.items():
        with open(folder / f"{name}.csv", "w", encoding="utf-8", newline="") as f:
            writer = csv.writer(f)
            writer.writerow(HEADERS[name])
            writer.writerows(rows)
    return folder


def _wrong_unit(t):
    new = len(t["patients"]) + 1
    t["patients"].append(patient(new))
    t["conditions"].append(diagnosis(new))
    t["medications"].append(prescription(new))
    t["observations"].append(hba1c(new, value="48", unit="mmol/mol"))


def _wrong_label(t):
    t["observations"].append(hba1c(1, value="48", unit="%"))


def _impossible_date(t):
    t["observations"].append(hba1c(1, date="2020-02-30T09:00:00Z"))


def _unknown_patient(t):
    t["observations"].append(hba1c(9999))


# (title, what we did, change to the folder, reason we expect in the log)
BAD_INPUTS = [
    ("Lab result in the wrong unit", "A new patient has an HbA1c of 48 mmol/mol instead of a percentage",
     _wrong_unit, "unit_converted"),
    ("Lab result with the wrong label", "An HbA1c of 48 is labelled %, which no living person can have",
     _wrong_label, "implausible_value"),
    ("Impossible date", "An HbA1c is dated 30 February 2020", _impossible_date, "impossible_date"),
    ("Unknown patient", "An HbA1c belongs to a patient who is not in patients.csv",
     _unknown_patient, "unknown_patient"),
]
