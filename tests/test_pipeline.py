"""All data here is invented (see clinical/sample.py)."""
import sqlite3
import sys
from contextlib import closing

import pytest

import check_answer
import run_pipeline
from clinical import privacy
from clinical.break_tests import run_bad_inputs
from clinical.drugs import generic_name
from clinical.ingest import InputError
from clinical.pipeline import run
from clinical.query import ClinicalData, QueryError
from clinical.rules import brand_drugs
from clinical.sample import (diagnosis, hba1c, healthy_folder, patient, prescription, write_folder)

KEY = "ab" * 32


@pytest.fixture
def build(tmp_path):
    (tmp_path / "id.key").write_text(KEY)

    def _build(tables, name="run", **options):
        write_folder(tmp_path / name / "in", tables)
        log = run(tmp_path / name / "in", tmp_path / name, tmp_path / "id.key", say=lambda _: None, **options)
        return log, ClinicalData(tmp_path / name / "clinical.db")
    return _build


def fetch(data, sql):
    with closing(sqlite3.connect(data.path)) as connection:
        return connection.execute(sql).fetchall()


def reasons(log):
    return {(r.file, r.reason): r.rows for r in log.summary().itertuples()}


# ---- the research question ----

def test_only_patients_who_meet_every_condition_are_counted(build, tmp_path):
    t = healthy_folder(12)
    extra = {
        20: dict(birth="2000-06-01", start="2018-05-31T23:59:59Z"),   # one day before turning 18
        21: dict(birth="2000-06-01", start="2018-06-01T00:00:00Z"),   # 18 today: counts
        22: dict(value="5.7"),                                        # not above 5.7
        23: dict(test="2015-03-01T23:00:00Z"),                        # same day, later hour
        24: dict(test="2015-03-02T00:00:01Z"),                        # next day: counts
        25: dict(diabetes=None),                                      # no diabetes
        26: dict(diabetes="2020-01-01"),                              # diagnosed later: counts
        27: dict(test="2014-01-01T00:00:00Z"),                        # tested before the drug
    }
    for n, x in extra.items():
        t["patients"].append(patient(n, birth=x.get("birth", "1960-05-10")))
        if x.get("diabetes", "2010-01-01"):
            t["conditions"].append(diagnosis(n, start=x.get("diabetes", "2010-01-01")))
        t["medications"].append(prescription(n, start=x.get("start", "2015-03-01T09:00:00Z")))
        t["observations"].append(hba1c(n, date=x.get("test", "2019-01-01T09:00:00Z"), value=x.get("value", "6.0")))
    _, data = build(t)
    assert data.research_question().count == 15
    assert check_answer.answer(tmp_path / "run" / "in") == 15


@pytest.mark.parametrize("value, unit, expected", [
    ("6.5", "%", 12),
    ("5.7", "%", 11),
    ("48", "mmol/mol", 12),       # 6.54%
    ("30", "mmol/mol", 11),       # 4.90%, despite the raw number being above 5.7
    ("48", " mmol/mol ", 12),
    ("6.5", "kg", 11),
    ("6.5", "", 11),
    ("48", "%", 11),             # outside the project's allowed percentage range
    ("high", "mmol/mol", 11),
    ("", "%", 11),
    ("inf", "%", 11),
])
def test_checker_and_pipeline_validate_hba1c_units(build, tmp_path, value, unit, expected):
    t = healthy_folder(12)
    t["observations"][0] = hba1c(1, value=value, unit=unit)
    _, data = build(t)
    assert check_answer.answer(tmp_path / "run" / "in") == expected
    assert data.research_question().count == expected


@pytest.mark.parametrize("value, unit, percent, expected", [
    ("38.78", "mmol/mol", 5.6995944, 11),
    ("5.7", "%", 5.7, 11),
    ("38.8", "mmol/mol", 5.701424, 12),
])
def test_hba1c_uses_unrounded_result(build, tmp_path, value, unit, percent, expected):
    # All three display as 5.70%, but only the last exceeds the threshold.
    t = healthy_folder(12)
    t["observations"][0] = hba1c(1, value=value, unit=unit)
    _, data = build(t)
    stored = fetch(data, "SELECT MIN(value) FROM lab WHERE code = '4548-4'")[0][0]
    assert stored == pytest.approx(percent, abs=1e-12)
    assert data.research_question().count == expected
    assert check_answer.answer(tmp_path / "run" / "in") == expected


def test_conversion_cannot_round_an_invalid_result_into_range(build, tmp_path):
    t = healthy_folder(12)
    t["observations"][0] = hba1c(1, value="195.11", unit="mmol/mol")  # just above 20%
    log, data = build(t)
    assert reasons(log)[("observations", "implausible_value")] == 1
    assert data.research_question().count == 11
    assert check_answer.answer(tmp_path / "run" / "in") == 11


def test_invalid_unit_cannot_lift_a_refusal(build, tmp_path):
    t = healthy_folder(10)
    t["observations"][0] = hba1c(1, unit="kg")
    _, data = build(t)
    assert check_answer.answer(tmp_path / "run" / "in") is None
    assert data.research_question().refused


def test_checker_counts_each_patient_once_across_units(build, tmp_path):
    t = healthy_folder(10)
    t["observations"].append(hba1c(1, value="48", unit="mmol/mol"))
    _, data = build(t)
    assert check_answer.answer(tmp_path / "run" / "in") == 10
    assert data.research_question().count == 10


def test_first_metformin_date_is_the_earliest_row(build):
    t = healthy_folder(12)
    t["medications"].append(prescription(1, start="2017-01-01T09:00:00Z"))   # a later refill changes nothing
    _, data = build(t)
    assert data.research_question().count == 12


def test_date_shift_changes_dates_but_not_the_answer(build):
    t = healthy_folder(12)
    t["patients"].append(patient(13, birth="1996-02-29"))                    # leap-day birthday
    t["conditions"].append(diagnosis(13))
    t["medications"].append(prescription(13, start="2014-02-28T09:00:00Z"))  # still 17
    t["observations"].append(hba1c(13))
    _, shifted = build(t, "shifted")
    _, plain = build(t, "plain", shift=False)
    assert shifted.research_question() == plain.research_question()
    assert shifted.research_question().count == 12
    dates = "SELECT patient_id, start_date FROM medication ORDER BY patient_id"
    assert all(a != b for a, b in zip(fetch(shifted, dates), fetch(plain, dates)))
    gap = "SELECT l.patient_id, julianday(l.date)-julianday(m.start_date) FROM lab l JOIN medication m USING (patient_id) ORDER BY 1"
    assert fetch(shifted, gap) == fetch(plain, gap)


# ---- cleaning ----

def test_every_kind_of_bad_row_is_logged_and_nothing_is_lost(build):
    t = healthy_folder(12)
    t["patients"] += [patient(1, birth="1999-01-01"), patient(14, birth="not a date"), ["", *patient(15)[1:]]]
    t["conditions"] += [diagnosis(1), ["2010-01-01", "", "", "v", "1", "x"], diagnosis(1, code=""),
                        diagnosis(1, start=""), diagnosis(1, start="1900-01-01"), diagnosis(1, start="2999-01-01"),
                        diagnosis(1, start="01/02/2010")]
    t["medications"] += [prescription(2, start="2016-01-05T00:00:00Z", stop="2016-01-01T00:00:00Z"),
                         prescription(2, start="2016-02-05T00:00:00Z", stop="2016-02-31T00:00:00Z")]
    t["observations"] += [hba1c(1, value=""), hba1c(1, value="high"), hba1c(1, unit=""), hba1c(1, value="nan"),
                          hba1c(1, unit="mg/dL"), hba1c(1, value="0.065")]
    log, data = build(t)
    assert reasons(log) == {
        ("patients", "duplicate_patient_id"): 1, ("patients", "bad_birth_date"): 1, ("patients", "missing_patient_id"): 1,
        ("conditions", "exact_copy"): 1, ("conditions", "missing_patient_id"): 1, ("conditions", "missing_code"): 1,
        ("conditions", "missing_date"): 1, ("conditions", "before_birth"): 1, ("conditions", "future_date"): 1,
        ("conditions", "impossible_date"): 1,
        ("medications", "stop_before_start"): 1, ("medications", "bad_stop_date"): 1,
        ("observations", "missing_value"): 1, ("observations", "not_a_number"): 2, ("observations", "unknown_unit"): 2,
        ("observations", "implausible_value"): 1,
    }
    for _, rows_in, kept, rejected, removed in log.file_counts().itertuples(index=False):
        assert rows_in == kept + rejected + removed
    assert data.research_question().count == 12


def test_logged_row_number_points_at_the_bad_row(build):
    t = healthy_folder(12)
    t["observations"].insert(4, hba1c(1, date="2020-02-30T09:00:00Z"))
    log, _ = build(t)
    assert log.rows()["row_number"].tolist() == [5]


@pytest.mark.parametrize("position", [0, 7, 12])     # first, middle and last row
@pytest.mark.parametrize("damage", ["too many", "too few"])
def test_row_with_wrong_number_of_columns_is_logged(build, position, damage):
    t = healthy_folder(12)
    row = diagnosis(1, code="123")
    t["conditions"].insert(position, row + ["extra"] if damage == "too many" else row[:-1])
    log, data = build(t)
    assert reasons(log) == {("conditions", "malformed_row"): 1}
    assert log.rows()["row_number"].tolist() == [position + 1]
    assert data.research_question().count == 12


def lab(n, code, name, value, unit):
    return ["2016-03-01T09:00:00Z", f"sample-patient-{n:04d}", "", code, name, value, unit, "numeric"]


def test_units_end_up_the_same_for_each_test(build):
    t = healthy_folder(12)
    protein, globulin = ("2885-2", "Protein"), ("10834-0", "Globulin")
    t["observations"] += [lab(1, *protein, "72.0", "g/dL"), lab(2, *protein, "7.2", "g/dL"), lab(3, *protein, "72", "g/L"),
                          lab(1, *globulin, "2.7", "g/L"), lab(2, *globulin, "2.7", "g/dL"), lab(3, *globulin, "27", "g/L")]
    _, data = build(t)
    rows = fetch(data, "SELECT code, value, unit, COUNT(*) FROM lab WHERE code != '4548-4' GROUP BY 1, 2, 3 ORDER BY 1")
    assert rows == [("10834-0", 2.7, "g/dL", 3), ("2885-2", 7.2, "g/dL", 3)]


def test_heart_trace_is_removed_but_the_row_stays(build):
    t = healthy_folder(12)
    t["observations"].append(["2016-03-01T09:00:00Z", "sample-patient-0001", "", "29303009",
                              "Electrocardiographic procedure", "0.03 0.02 " * 50, "null", "text"])
    _, data = build(t)
    assert fetch(data, "SELECT text_value FROM lab WHERE code = '29303009'") == [("[removed]",)]


def test_ages_of_90_and_over_are_grouped(build):
    t = healthy_folder(12)
    t["patients"].append(patient(13, birth="1915-01-01"))
    t["conditions"].append(diagnosis(13))
    _, data = build(t)
    assert max(fetch(data, "SELECT age FROM condition"))[0] == 90


@pytest.mark.parametrize("description, expected", [
    ("24 HR Metformin hydrochloride 500 MG Extended Release Oral Tablet", "metformin"),
    ("amLODIPine 2.5 MG Oral Tablet", "amlodipine"),
    ("Acetaminophen 325 MG / oxyCODONE Hydrochloride 5 MG Oral Tablet", "acetaminophen / oxycodone"),
    ("Metformin hydrochloride 500 MG / sitagliptin 50 MG Oral Tablet", "metformin / sitagliptin"),
    ("Sodium Chloride 9 MG/ML Injectable Solution", "sodium chloride"),
])
def test_generic_names(description, expected):
    assert generic_name("0", description, {}) == expected


def test_brand_names_use_the_table():
    assert generic_name("807283", "Mirena 52 MG Intrauterine System", brand_drugs()) == "levonorgestrel"


# ---- privacy ----

def test_no_identifier_or_real_date_is_in_the_output_file(build):
    t = healthy_folder(12)
    _, data = build(t)
    content = data.path.read_bytes().lower()
    for person in t["patients"]:
        for private in (*person[:2], *person[3:8], person[11]):
            assert private.lower().encode() not in content
    for private in (b"sample-visit", b"sample-payer", b"2015-03-01"):
        assert private not in content


def test_made_up_ids_are_stable_and_depend_on_the_key(build, tmp_path):
    ids = "SELECT patient_id FROM patient ORDER BY 1"
    first = fetch(build(healthy_folder(), "a")[1], ids)
    assert first == fetch(build(healthy_folder(), "b")[1], ids)
    (tmp_path / "id.key").write_text("cd" * 32)
    assert first != fetch(build(healthy_folder(), "c")[1], ids)


@pytest.mark.parametrize("leak", ["Samplelast3", "seen by dr, SSN 999-00-0003 ok", "id=sample-patient-0003", "lives at 3 Sample Street now"])
def test_a_leaked_identifier_stops_the_run(build, tmp_path, leak):
    t = healthy_folder(12)
    t["conditions"].append(diagnosis(1, code="123", name=leak))
    with pytest.raises(privacy.PrivacyError) as error:
        build(t)
    assert leak not in str(error.value)
    assert not list((tmp_path / "run").glob("clinical.*"))


@pytest.mark.parametrize("leak", [
    "Patient May Bell", "Reviewed by MAY BELL.", "Bell, May", "May", "Bell", "Reed",
    "Patient May Reed", "Reed, May", "Seen by Samplelast3.", "Patient Samplefirst2",
    "Born in Sampletown, Samplestate US.", "Lives at 3 Sample Street.",
    "Licence: S99900003.", "Passport: X99900003X.",
])
def test_private_text_blocks_release(build, tmp_path, leak):
    t = healthy_folder()
    t["patients"][0][6:9] = ["May", "Bell", "Reed"]
    t["conditions"][0][-1] = leak
    with pytest.raises(privacy.PrivacyError) as error:
        build(t)
    assert str(error.value) == "A real identifier was found in condition.name. Draft discarded."
    assert not list((tmp_path / "run").glob("clinical.*"))


@pytest.mark.parametrize("source, column, original", [
    ("conditions", 3, "condition-visit"),
    ("medications", 4, "medication-visit"),
    ("observations", 2, "lab-visit"),
    ("medications", 3, "payer-X"),
])
def test_original_id_in_lab_text_preserves_previous_database(build, tmp_path, source, column, original):
    _, previous = build(healthy_folder())
    before = previous.path.read_bytes()
    t = healthy_folder()
    t[source][0][column] = original
    t["observations"].append(["2016-03-01", t["patients"][0][0], "", "note", "Note",
                              f"Reference: {original}.", "", "text"])
    with pytest.raises(privacy.PrivacyError) as error:
        build(t)
    assert str(error.value) == "A real identifier was found in lab.text_value. Draft discarded."
    assert not previous.path.with_suffix(".draft").exists()
    assert previous.path.read_bytes() == before


@pytest.mark.parametrize("first_id, note", [
    (1, "Patient ID: 4"),
    (1, "Patient ID: (4)"),
    (1, "Patient ID: [4]"),
    (1, "Patient ID is 4"),
    (495, "Patient ID: 498"),
    (860970, "Patient ID: 860973"),
    (900000001, "Patient ID: 900000004"),
])
def test_numbered_ids_allow_clinical_numbers_but_block_labelled_ids(build, first_id, note):
    # The IDs overlap with type 2, a dose of 500 mg and the drug code 860975.
    t = healthy_folder()
    for i, patient_row in enumerate(t["patients"]):
        number = patient_row[0] = str(first_id + i)
        t["conditions"][i][2:4] = [number, number]
        t["medications"][i][2], t["medications"][i][4] = number, number
        t["observations"][i][1:3] = [number, number]
        t["conditions"][i][-1] = "Type 2 diabetes, Metformin 500 MG"
    _, data = build(t)
    assert data.research_question().count == 12
    previous = data.path.read_bytes()
    t["conditions"][0][-1] = f"A note: {note}."
    with pytest.raises(privacy.PrivacyError) as error:
        build(t)
    assert str(error.value) == "A real identifier was found in condition.name. Draft discarded."
    assert not data.path.with_suffix(".draft").exists()
    assert data.path.read_bytes() == previous


@pytest.mark.parametrize("source, column, original, note", [
    ("patients", 0, "AB1", "Patient ID: AB1"),
    ("patients", 0, "AB1", "Patient ID is (ab1)"),
    ("conditions", 3, "12345678", "Visit ID: [12345678]"),
    ("medications", 4, "42", "Encounter_ID={42}"),
    ("patients", 0, "ABCDEFGH", "Patient ID: ABCDEFGH"),
    ("conditions", 3, "12345678", "Visit ID: 12345678"),
    ("medications", 4, "42", "Encounter_ID=42"),
    ("observations", 2, "7", "Visit #7"),
    ("medications", 3, "P2", "Payer ID: P2"),
    ("patients", 5, "ABCDEFGH", "Passport: abcdefgh."),
    ("patients", 4, "A1", "Driver's licence number: A1"),
    ("patients", 3, "1234", "SSN: 1234"),
])
def test_labelled_id_in_lab_text_is_blocked(build, tmp_path, source, column, original, note):
    t = healthy_folder()
    t[source][0][column] = original
    if source == "patients" and column == 0:
        t["conditions"][0][2] = t["medications"][0][2] = t["observations"][0][1] = original
    t["observations"].append(["2017-01-01", t["patients"][0][0], "", "note", "Note", note, "", "text"])
    with pytest.raises(privacy.PrivacyError) as error:
        build(t)
    assert str(error.value) == "A real identifier was found in lab.text_value. Draft discarded."
    assert not list((tmp_path / "run").glob("clinical.*"))


def test_short_ids_require_a_label_and_an_exact_match(build):
    t = healthy_folder()
    t["conditions"][0][3] = "4"
    t["conditions"][0][-1] = "Type 4, visit ID: 40, patient ID: 14, lab 4548-4"
    t["conditions"][1][-1] = "Visit ID: (40), patient ID is [14], visit ID: (4548-4)"
    t["conditions"][2][-1] = "Patient ID: [2026-04-04], type (4), dose [4] mg"
    _, data = build(t)
    assert data.research_question().count == 12


@pytest.mark.parametrize("placeholder", ["None", "Unknown", "N/A", "0", "X"])
def test_placeholder_in_an_id_column_does_not_stop_the_run(build, placeholder):
    t = healthy_folder()
    t["patients"][0][5] = placeholder
    t["conditions"][0][-1] = f"Result {placeholder} recorded"
    _, data = build(t)
    assert data.research_question().count == 12


def test_common_words_and_clinical_terms_are_allowed(build):
    t = healthy_folder()
    t["patients"][0][6:9] = ["May", "Bell", "Reed"]
    t["conditions"][0][-1] = "Patient may experience pain"
    t["conditions"][1][-1] = "Bell's palsy"
    _, data = build(t)
    assert data.research_question().count == 12


# ---- queries ----

def test_counts_under_ten_are_refused_including_zero(build):
    _, data = build(healthy_folder(10))
    assert data.count_patients(diagnosis="44054006").count == 10
    few, none = data.count_patients(drug="metformin", sex="M"), data.count_patients(diagnosis="no-such-code")
    assert few.refused and none.refused and few == none      # 5 and 0 look identical


@pytest.mark.parametrize("matches", range(11))
def test_checker_and_api_agree_at_privacy_boundary(build, tmp_path, matches):
    t = healthy_folder(12)
    for row in t["observations"][matches:]:
        row[5] = "5.7"
    _, data = build(t)
    expected = None if matches < 10 else 10
    assert check_answer.answer(tmp_path / "run" / "in") == expected
    result = data.research_question()
    assert result.count == expected
    if matches < 10:
        assert result.message == "Refused: fewer than 10 patients match."


@pytest.mark.parametrize("size", [5, 9, 10])
def test_cleaning_report_protects_small_totals_after_deduplication(build, size):
    t = healthy_folder(size)
    t["patients"].extend(t["patients"][0].copy() for _ in range(5))
    _, data = build(t)
    patients = next(row for row in data.file_report() if row[0] == "patients")
    if size < 10:
        assert patients[1:] == (None, None, None, None)
        assert all(row[3] is None for row in data.reason_report())
        assert all(row[2] is None for row in data.normalized_report())
    else:
        assert patients[1:] == (None, 10, None, None)   # 15 in, 5 removed: hidden with the reason


@pytest.mark.parametrize("copies, expected", [
    (0, (20, 20, 0, 0)), (1, (None, 20, None, None)), (9, (None, 20, None, None)), (10, (30, 20, 0, 10))])
def test_file_table_never_shows_a_patient_count_hidden_in_the_reasons(build, copies, expected):
    t = healthy_folder(20)
    t["patients"].extend(t["patients"][i].copy() for i in range(copies))
    _, data = build(t)
    assert data.file_report()[0] == ("patients", *expected)
    assert [row[3] for row in data.reason_report()] == ([] if copies == 0 else [copies if copies >= 10 else None])


def test_patient_corrections_are_protected_but_lab_errors_are_row_counts(build):
    t = healthy_folder()
    t["patients"][0][1] = "invalid"
    t["observations"].append(hba1c(1, unit="kg"))
    _, data = build(t)
    counts = {reason: count for _, _, reason, count, _ in data.reason_report()}
    assert counts["bad_birth_date"] is None
    assert counts["unknown_unit"] == 1


def test_both_terminal_commands_refuse_a_small_dataset(tmp_path, monkeypatch, capsys):
    folder = write_folder(tmp_path / "in", healthy_folder(5))
    args = ["--data", str(folder)]
    monkeypatch.setattr(sys, "argv", ["check_answer.py", *args])
    check_answer.main()
    refusal = "Refused: fewer than 10 patients match."
    assert capsys.readouterr().out.strip() == refusal
    monkeypatch.setattr(sys, "argv", ["run_pipeline.py", *args, "--out", str(tmp_path),
                                     "--key-file", str(tmp_path / "test.key")])
    run_pipeline.main()
    output = capsys.readouterr().out
    assert "ANSWER: " + refusal in output
    for name in ("patients", "conditions", "medications", "observations"):
        line = next(line for line in output.splitlines() if line.startswith(name))
        assert line.split() == [name] + ["Refused"] * 4


def test_rare_items_are_not_listed(build):
    t = healthy_folder(12)
    t["conditions"].append(diagnosis(1, code="999", name="Rare condition"))
    _, data = build(t)
    assert [code for code, _ in data.diagnoses()] == ["44054006"]


@pytest.mark.parametrize("question", [
    {}, {"sex": "F"}, {"lab": "4548-4"}, {"lab": "4548-4", "compare": "> 0 OR 1=1 --", "value": 1},
    {"diagnosis": "1", "min_age_at_drug_start": 18}, {"drug": "metformin", "lab_after_drug_start": True},
])
def test_unclear_questions_are_rejected(build, question):
    _, data = build(healthy_folder())
    with pytest.raises(QueryError):
        data.count_patients(**question)


@pytest.mark.parametrize("filters, message", [
    ({"value": bad}, "Lab value")
    for bad in [float("nan"), float("inf"), -float("inf"), "NaN", "1e999", "abc", "", True, [], 10**400]
] + [
    ({"min_age_at_drug_start": bad}, "Minimum age")
    for bad in [-1, 18.9, "18.9", 91, True, float("inf"), float("nan"), "", [], 10**400]
] + [
    ({"diagnosis": "  "}, "Diagnosis"),
    ({"diagnosis": False}, "Diagnosis"),
    ({"drug": "  "}, "Drug"),
    ({"drug": 123}, "Drug"),
    ({"lab": "  "}, "Lab code"),
    ({"lab": {}}, "Lab code"),
    ({"compare": "="}, "Comparison"),
    ({"compare": []}, "Comparison"),
    ({"sex": "invalid"}, "Sex"),
    ({"sex": []}, "Sex"),
    ({"lab_after_drug_start": "false"}, "Lab timing"),
    ({"lab_after_drug_start": 1}, "Lab timing"),
    ({"lab": None, "value": None, "compare": "<"}, "Choose a lab"),
])
def test_invalid_filters_stop_before_sql(tmp_path, monkeypatch, filters, message):
    path = tmp_path / "empty.db"
    path.touch()
    data = ClinicalData(path)
    monkeypatch.setattr(data, "_rows", lambda *args: pytest.fail("Invalid query reached SQL"))
    question = dict(diagnosis="44054006", drug="metformin", lab="4548-4", value=5.7)
    question.update(filters)
    with pytest.raises(QueryError, match=message):
        data.count_patients(**question)


def test_valid_filters_keep_their_meaning(build):
    _, data = build(healthy_folder(20))
    assert data.count_patients(diagnosis=44054006, drug=" Metformin ", lab=" 4548-4 ",
                               value="5.7", min_age_at_drug_start="18", lab_after_drug_start=True).count == 20
    assert data.count_patients(drug="metformin", min_age_at_drug_start=0, sex="F").count == 10
    assert data.count_patients(drug="metformin", min_age_at_drug_start=18.0, sex="M").count == 10
    assert data.count_patients(drug="metformin", min_age_at_drug_start=90).refused
    assert data.count_patients(drug="metformin", sex="unknown").refused
    assert data.count_patients(lab="4548-4", value=-1).count == 20
    for operator in [">=", "<="]:
        assert data.count_patients(lab="4548-4", compare=operator, value=6.5).count == 20
    for operator in [">", "<"]:
        assert data.count_patients(lab="4548-4", compare=operator, value=6.5).refused


def test_sql_in_a_filter_is_treated_as_plain_text(build):
    _, data = build(healthy_folder())
    assert data.count_patients(diagnosis="' OR '1'='1").refused


# ---- unusable folders, and the demo ----

def test_missing_file_and_missing_column_give_clear_errors(build, tmp_path):
    folder = write_folder(tmp_path / "bad", healthy_folder())
    (folder / "patients.csv").write_text("Id,GENDER\n1,F\n")
    with pytest.raises(InputError, match="BIRTHDATE"):
        run(folder, tmp_path / "out", tmp_path / "id.key", say=lambda _: None)
    (folder / "patients.csv").unlink()
    with pytest.raises(InputError, match="Missing file"):
        run(folder, tmp_path / "out", tmp_path / "id.key", say=lambda _: None)


def test_all_bad_input_demos_pass():
    results = run_bad_inputs()
    assert len(results) == 6 and all(r["passed"] for r in results), results


def test_single_patient_demo_really_matches_one(monkeypatch):
    # Observe the actual count only in this test, before the API hides it.
    counts = []
    protect = ClinicalData.protect

    def record_count(count):
        counts.append(count)
        return protect(count)

    monkeypatch.setattr(ClinicalData, "protect", staticmethod(record_count))
    demo = run_bad_inputs()[-2]
    assert counts[-5:] == [12, 11, 1, 12, 11]   # the last two are the linked questions
    assert demo["passed"]
    assert demo["answer_before"] is None and demo["answer_after"] is None
    assert demo["response"] == "Refused: fewer than 10 patients match."


@pytest.mark.parametrize("high_results", [0, 2])
def test_single_patient_demo_fails_for_other_refused_counts(monkeypatch, high_results):
    from clinical import break_tests

    def sample(size):
        tables = healthy_folder(size)
        if high_results == 2:
            tables["observations"][1] = hba1c(2, value="8.3")
        return tables

    monkeypatch.setattr(break_tests, "healthy_folder", sample)
    if high_results == 0:
        monkeypatch.setattr(break_tests, "hba1c", lambda n, value: hba1c(n, value="8.0"))
    demo = run_bad_inputs()[-2]
    assert not demo["passed"]
    assert demo["response"] == "Refused: fewer than 10 patients match."


# ---- damaged files must stop the run with a clear message, never lose rows ----

def change_file(name, change):
    return lambda folder: (folder / name).write_bytes(change((folder / name).read_bytes()))


def stray_quote(row_number):
    def change(content):
        lines = content.split(b"\r\n")
        lines[row_number] = lines[row_number].replace(b",Hemoglobin", b',"Hemoglobin')
        return b"\r\n".join(lines)
    return change


@pytest.mark.parametrize("damage, message", [
    (change_file("observations.csv", stray_quote(1)), "stray quote"),
    (change_file("observations.csv", stray_quote(5)), "stray quote"),
    (change_file("observations.csv", stray_quote(12)), "stray quote"),
    (change_file("conditions.csv", lambda c: b""), "conditions.csv is empty"),
    (change_file("patients.csv", lambda c: c.replace(b"Samplefirst1,", b"Jos\xe9,")), "UTF-8"),
    (change_file("patients.csv", lambda c: c.splitlines()[0] + b"\r\n"), "no usable patients"),
])
def test_damaged_file_stops_the_run(tmp_path, damage, message):
    folder = write_folder(tmp_path / "in", healthy_folder(12))
    damage(folder)
    with pytest.raises(InputError, match=message):
        run(folder, tmp_path / "out", tmp_path / "id.key", say=lambda _: None)
    assert not (tmp_path / "out" / "clinical.db").exists()


def test_quotes_and_blank_lines_that_are_fine_still_work(build, tmp_path):
    t = healthy_folder(12)
    t["conditions"].append(diagnosis(1, code="123", name='Pain, "sharp"'))
    folder = write_folder(tmp_path / "in", t)
    change_file("conditions.csv", lambda c: c.replace(b"\r\n", b"\r\n\r\n"))(folder)
    log = run(folder, tmp_path / "out", tmp_path / "id.key", say=lambda _: None)
    assert reasons(log) == {} and log.rows_in["conditions"] == 13


def test_damaged_key_file_stops_the_run(tmp_path):
    folder = write_folder(tmp_path / "in", healthy_folder(12))
    (tmp_path / "id.key").write_text("hello")
    with pytest.raises(privacy.PrivacyError, match="key file"):
        run(folder, tmp_path / "out", tmp_path / "id.key", say=lambda _: None)
    assert (tmp_path / "id.key").read_text() == "hello"      # never overwritten
