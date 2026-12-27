"""Runs the steps in order: read, clean, protect, save, check."""
import os
import sqlite3
from pathlib import Path

import pandas as pd

from . import ingest, normalize, privacy
from .rowlog import RowLog

SCHEMA = """
CREATE TABLE patient (patient_id TEXT PRIMARY KEY, sex TEXT NOT NULL);
CREATE TABLE condition (
    patient_id TEXT NOT NULL REFERENCES patient, encounter_id TEXT, code TEXT NOT NULL, name TEXT,
    start_date TEXT NOT NULL, stop_date TEXT, age INTEGER, after_death INTEGER, conflicting INTEGER);
CREATE TABLE medication (
    patient_id TEXT NOT NULL REFERENCES patient, encounter_id TEXT, code TEXT NOT NULL, drug TEXT NOT NULL,
    start_date TEXT NOT NULL, stop_date TEXT, age INTEGER, after_death INTEGER, conflicting INTEGER);
CREATE TABLE lab (
    patient_id TEXT NOT NULL REFERENCES patient, encounter_id TEXT, code TEXT NOT NULL, name TEXT,
    date TEXT NOT NULL, value REAL, unit TEXT, text_value TEXT, age INTEGER,
    after_death INTEGER, conflicting INTEGER);
CREATE TABLE drug_ingredient (drug TEXT NOT NULL, ingredient TEXT NOT NULL);
CREATE TABLE report_files (file TEXT, rows_in INTEGER, rows_kept INTEGER, rows_rejected INTEGER, rows_removed INTEGER);
CREATE TABLE report_reasons (file TEXT, action TEXT, reason TEXT, rows INTEGER, explanation TEXT);
CREATE TABLE report_normalized (file TEXT, change TEXT, rows INTEGER);
CREATE TABLE report_rows (file TEXT, row_number INTEGER, action TEXT, reason TEXT);
"""
INDEXES = """
CREATE INDEX condition_code ON condition (code, patient_id);
CREATE INDEX medication_drug ON medication (drug, patient_id, start_date);
CREATE INDEX lab_code ON lab (code, patient_id, date, value);
"""


def run(data_folder, output_folder, key_file, today=None, shift=True, say=print):
    """Build <output_folder>/clinical.db. Returns the RowLog. `shift=False` is only for tests."""
    today = pd.Timestamp(today or pd.Timestamp.now().date())
    log, raw, identifiers = RowLog(), {}, set()
    key = privacy.load_or_create_key(key_file)

    for name in ("patients", "conditions", "medications", "observations"):
        say(f"Reading {name}.csv")
        raw[name], found = ingest.read_csv(data_folder, name, log)
        identifiers |= found

    say("Cleaning")
    patients = normalize.clean_patients(raw.pop("patients"), log)
    if patients.empty:
        raise ingest.InputError("patients.csv has no usable patients.")
    conditions = normalize.clean_conditions(raw.pop("conditions"), patients, today, log)
    medications = normalize.clean_medications(raw.pop("medications"), patients, today, log)
    labs = normalize.clean_observations(raw.pop("observations"), patients, today, log)

    say("Replacing IDs and shifting dates")
    ids = pd.Series(patients.index, index=patients.index)
    new_ids = privacy.made_up_ids(ids, key, "patient", "P")
    days = privacy.shift_days(ids, key) if shift else pd.Series(0, index=patients.index)

    def protect(frame, columns):
        """Pick the output columns. Anything not named here stays behind."""
        moved = frame["PATIENT"].map(days)
        out = {
            "patient_id": frame["PATIENT"].map(new_ids),
            "encounter_id": privacy.made_up_ids(frame["ENCOUNTER"], key, "encounter", "E"),
            "code": frame["CODE"],
        }
        for new_name, old_name in columns.items():
            is_date = old_name in ("date", "stop")
            out[new_name] = privacy.shifted_text(frame[old_name], moved) if is_date else frame[old_name]
        return pd.DataFrame(out)

    flags = {"age": "age", "after_death": "after_death", "conflicting": "conflicting"}
    period = {"start_date": "date", "stop_date": "stop"}
    drugs = sorted(medications["drug"].unique())
    tables = {
        # Sorted by made-up ID, so the order gives no hint about the original file
        "patient": pd.DataFrame({"patient_id": new_ids, "sex": patients["sex"]}).sort_values("patient_id"),
        "condition": protect(conditions, {"name": "DESCRIPTION", **period, **flags}),
        "medication": protect(medications, {"drug": "drug", **period, **flags}),
        "lab": protect(labs, {"name": "test", "date": "date", "value": "value", "unit": "unit",
                              "text_value": "text", **flags}),
        "drug_ingredient": pd.DataFrame([(d, i) for d in drugs for i in d.split(" / ")], columns=["drug", "ingredient"]),
        "report_files": log.file_counts(),
        "report_reasons": log.summary(),
        "report_normalized": pd.DataFrame(log.normalized, columns=["file", "change", "rows"]),
        "report_rows": log.rows(),
    }
    for name in ("condition", "medication", "lab"):
        tables[name] = tables[name].sort_values("patient_id", kind="stable")

    say("Saving and checking privacy")
    save(tables, identifiers, Path(output_folder) / "clinical.db", say)
    return log


def save(tables, identifiers, target, say=print):
    """Write to a temporary file first. It only becomes clinical.db if the privacy check passes."""
    target.parent.mkdir(parents=True, exist_ok=True)
    draft = target.with_suffix(".draft")
    draft.unlink(missing_ok=True)
    connection = sqlite3.connect(draft)
    try:
        connection.executescript("PRAGMA journal_mode=OFF; PRAGMA synchronous=OFF;" + SCHEMA)
        for name, frame in tables.items():
            clean = frame.astype(object).where(frame.notna(), None)
            marks = ",".join("?" * len(frame.columns))
            connection.executemany(f"INSERT INTO {name} ({','.join(frame.columns)}) VALUES ({marks})",
                                   clean.itertuples(index=False, name=None))
        connection.executescript(INDEXES)
        connection.commit()
        checked = privacy.check_no_identifiers(connection, identifiers)
        say(f"Privacy check passed: {checked:,} different text values, no real identifier found")
    except BaseException:
        connection.close()
        draft.unlink(missing_ok=True)
        raise
    connection.close()
    os.replace(draft, target)
