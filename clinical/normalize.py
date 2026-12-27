"""Step 2: check and clean each file. Bad rows leave through `reject`, which always logs them."""
import re

import numpy as np
import pandas as pd

from . import rules
from .drugs import generic_name

DATE = re.compile(r"^(\d{4}-\d{2}-\d{2})(?:[T ]\d{2}:\d{2}(?::\d{2}(?:\.\d+)?)?(?:Z|[+-]\d{2}:?\d{2})?)?$")


def reject(frame, bad, log, file, reason):
    log.add(file, reason, frame.index[bad])
    return frame[~bad]


def to_date(text):
    """Use the calendar date as written and drop the time. Anything that is not real becomes NaT."""
    lookup = {}
    for value in text.unique():
        match = DATE.match(value)
        lookup[value] = match.group(1) if match else None
    return pd.to_datetime(text.map(lookup), format="%Y-%m-%d", errors="coerce").astype("datetime64[s]")


def age_in_years(birth, date):
    had_birthday = (date.dt.month * 100 + date.dt.day) >= (birth.dt.month * 100 + birth.dt.day)
    return date.dt.year - birth.dt.year - (~had_birthday).astype(int)


def clean_patients(frame, log):
    file = "patients"
    frame = frame.assign(Id=frame["Id"].str.lower())
    frame = reject(frame, frame["Id"] == "", log, file, "missing_patient_id")
    frame = reject(frame, frame.duplicated("Id"), log, file, "duplicate_patient_id")
    birth, death = to_date(frame["BIRTHDATE"]), to_date(frame["DEATHDATE"])
    log.add(file, "bad_birth_date", frame.index[birth.isna()])
    log.add(file, "bad_death_date", frame.index[death.isna() & (frame["DEATHDATE"] != "")])
    sex = frame["GENDER"].str.upper().where(frame["GENDER"].str.upper().isin(["M", "F"]), "unknown")
    log.rows_kept[file] = len(frame)
    return pd.DataFrame({"sex": sex.values, "birth": birth.values, "death": death.values}, index=frame["Id"].values)


def clean_events(frame, file, date_column, patients, today, log):
    """Checks shared by conditions, medications and observations."""
    frame = frame.assign(PATIENT=frame["PATIENT"].str.lower())
    frame = reject(frame, frame["PATIENT"] == "", log, file, "missing_patient_id")
    frame = reject(frame, ~frame["PATIENT"].isin(patients.index), log, file, "unknown_patient")
    frame = reject(frame, frame["CODE"] == "", log, file, "missing_code")
    frame = reject(frame, frame[date_column] == "", log, file, "missing_date")

    frame = frame.assign(date=to_date(frame[date_column]))
    frame = reject(frame, frame["date"].isna(), log, file, "impossible_date")
    frame = reject(frame, frame["date"] > today, log, file, "future_date")
    birth = frame["PATIENT"].map(patients["birth"])
    frame = reject(frame, frame["date"] < birth, log, file, "before_birth")
    with_time = frame[date_column].str.len() > 10
    log.add_normalized(file, "Date and time shortened to YYYY-MM-DD", with_time.sum())

    age = age_in_years(frame["PATIENT"].map(patients["birth"]), frame["date"])
    after_death = frame["date"] > frame["PATIENT"].map(patients["death"])
    log.add(file, "after_death", frame.index[after_death])
    log.add_normalized(file, "Age 90 and over grouped as 90", (age > rules.MAX_AGE).sum())
    return frame.assign(age=age.clip(upper=rules.MAX_AGE).astype("Int64"), after_death=after_death.astype(int))


def flag_conflicts(frame, same, file, log):
    repeated = frame.duplicated(same, keep=False)
    log.add(file, "conflicting_repeat", frame.index[repeated])
    return frame.assign(conflicting=repeated.astype(int))


def clean_stop(frame, file, log):
    stop = to_date(frame["STOP"])
    log.add(file, "bad_stop_date", frame.index[stop.isna() & (frame["STOP"] != "")])
    too_early = stop < frame["date"]
    log.add(file, "stop_before_start", frame.index[too_early])
    return frame.assign(stop=stop.mask(too_early))


def clean_conditions(frame, patients, today, log):
    file = "conditions"
    frame = clean_events(frame, file, "START", patients, today, log)
    frame = clean_stop(frame, file, log)
    frame = flag_conflicts(frame, ["PATIENT", "CODE", "START", "STOP", "ENCOUNTER"], file, log)
    log.rows_kept[file] = len(frame)
    return frame


def clean_medications(frame, patients, today, log):
    file = "medications"
    frame = clean_events(frame, file, "START", patients, today, log)
    frame = clean_stop(frame, file, log)
    frame = flag_conflicts(frame, ["PATIENT", "CODE", "START", "STOP", "ENCOUNTER"], file, log)
    brands = rules.brand_drugs()
    pairs = frame[["CODE", "DESCRIPTION"]].drop_duplicates()
    names = {(c, d): generic_name(c, d, brands) for c, d in pairs.itertuples(index=False)}
    frame = frame.assign(drug=[names[pair] for pair in zip(frame["CODE"], frame["DESCRIPTION"])])
    log.add_normalized(file, "Drug description replaced by generic name", (frame["drug"] != frame["DESCRIPTION"]).sum())
    log.rows_kept[file] = len(frame)
    return frame


def clean_observations(frame, patients, today, log):
    file = "observations"
    frame = clean_events(frame, file, "DATE", patients, today, log)
    frame = reject(frame, frame["VALUE"] == "", log, file, "missing_value")

    standards = rules.lab_standards()
    numeric = frame["CODE"].isin(list(standards)) | (frame["TYPE"].str.lower() == "numeric")
    words, numbers = frame[~numeric], frame[numeric]

    # Results in words, such as smoking status
    trace = words["VALUE"].str.len() > rules.MAX_TEXT_VALUE
    log.add(file, "trace_removed", words.index[trace])
    words = words.assign(value=np.nan, text=words["VALUE"].mask(trace, "[removed]"), unit="")

    # Results in numbers
    value = pd.to_numeric(numbers["VALUE"], errors="coerce").replace([np.inf, -np.inf], np.nan)
    numbers = reject(numbers.assign(value=value, text=None), value.isna(), log, file, "not_a_number")
    numbers = standard_units(numbers, standards, log)

    frame = pd.concat([numbers, words]).sort_index()
    # Last, so a rejected row cannot cast doubt on a good one. DESCRIPTION is needed because
    # the raw data uses one code (5767-9) for both the appearance and the odor of urine.
    frame = flag_conflicts(frame, ["PATIENT", "CODE", "DESCRIPTION", "DATE", "ENCOUNTER", "unit"], file, log)
    names = {code: name for code, (name, _) in standards.items()}
    renamed = frame["CODE"].map(names).fillna(frame["DESCRIPTION"])
    log.add_normalized(file, "Test name changed to one name per test", (renamed != frame["DESCRIPTION"]).sum())
    log.rows_kept[file] = len(frame)
    return frame.assign(test=renamed)


def standard_units(frame, standards, log):
    """Bring every numeric result to the one standard unit of its test."""
    file = "observations"
    unit = frame["UNITS"].replace(rules.UNIT_ALIASES)
    code, value = frame["CODE"], frame["value"].copy()

    # Rows whose label does not fit their value (see rules.py)
    protein = (code == rules.TOTAL_PROTEIN) & (unit == "g/dL") & (value > rules.PROTEIN_G_PER_L_ABOVE)
    value[protein] = (value[protein] / 10).round(2)
    log.add(file, "protein_wrong_label", frame.index[protein])
    globulin = (code == rules.GLOBULIN) & (unit == "g/L") & (value < rules.GLOBULIN_G_PER_DL_BELOW)
    unit = unit.mask(globulin, "g/dL")
    log.add(file, "globulin_wrong_label", frame.index[globulin])

    # A test that is not in lab_units.csv uses its own most common unit
    target = code.map({c: u for c, (_, u) in standards.items()})
    new = target.isna()
    if new.any():
        common = unit[new].groupby(code[new]).agg(lambda u: u.mode().iloc[0])
        target = target.fillna(code.map(common))

    for (test, found), (multiply, add) in rules.CONVERSIONS.items():
        rows = (code == test) & (unit == found) & (target != found)
        if not rows.any():
            continue
        converted = value[rows] * multiply + add
        # HbA1c thresholds and range checks need the full converted percentage.
        value[rows] = converted if test == rules.HBA1C else converted.round(2)
        unit = unit.mask(rows, target)
        if (multiply, add) == (1.0, 0.0):
            log.add_normalized(file, f"Unit {found} renamed for test {test}", rows.sum())
        else:
            log.add(file, "unit_converted", frame.index[rows])

    log.add_normalized(file, "Unit spelling made the same", (frame["UNITS"].isin(rules.UNIT_ALIASES)).sum())
    frame = frame.assign(value=value, unit=unit)
    frame = reject(frame, unit != target, log, file, "unknown_unit")
    impossible = pd.Series(False, index=frame.index)
    for test, (low, high) in rules.POSSIBLE_RANGE.items():
        impossible |= (frame["CODE"] == test) & ~frame["value"].between(low, high)
    return reject(frame, impossible, log, file, "implausible_value")
