from pathlib import Path

from streamlit.testing.v1 import AppTest

from clinical.pipeline import run
from clinical.sample import healthy_folder, write_folder

APP = str(Path(__file__).resolve().parent.parent / "app.py")


def open_app(tmp_path, monkeypatch, patients):
    tables = healthy_folder(patients) if isinstance(patients, int) else patients
    write_folder(tmp_path / "in", tables)
    run(tmp_path / "in", tmp_path, tmp_path / "id.key", say=lambda _: None)
    monkeypatch.setenv("SAFECOHORT_DB", str(tmp_path / "clinical.db"))
    app = AppTest.from_file(APP, default_timeout=60).run()
    assert not app.exception
    return app


def press(app, label):
    app = next(b for b in app.button if b.label == label).click().run()
    assert not app.exception
    return app


def test_answer_query_and_bad_inputs(tmp_path, monkeypatch):
    app = open_app(tmp_path, monkeypatch, 12)
    assert app.metric[0].value == "12 patients"
    assert press(app, "Count patients").success[0].value == "12 patients match."
    next(s for s in app.selectbox if s.label == "Sex").select("F")
    assert "Refused" in press(app, "Count patients").error[0].value
    text = " ".join(m.value for m in press(app, "Run the bad inputs").markdown)
    assert text.count(": handled") == 6
    last_demo = text.split("Query built to single out one patient")[-1]
    assert "HbA1c above 8%" in last_demo
    assert "Response: Refused: fewer than 10 patients match." in last_demo
    assert "Research answer:" not in last_demo


def test_clearing_lab_also_clears_its_comparison(tmp_path, monkeypatch):
    app = open_app(tmp_path, monkeypatch, 12)
    next(s for s in app.selectbox if s.label == "Result is").select("<").run()
    next(s for s in app.selectbox if s.label == "Lab test").select("Any").run()
    assert press(app, "Count patients").success[0].value == "12 patients match."


def test_a_question_linked_to_the_shown_answer_is_refused(tmp_path, monkeypatch):
    # 20 match the research question. 3 more were high only before metformin, like the real 70 and 66.
    t = healthy_folder(23)
    for row in t["observations"][:3]:
        row[0] = "2014-01-01T09:00:00Z"
    app = open_app(tmp_path, monkeypatch, t)
    assert app.metric[0].value == "20 patients"
    assert "together with an earlier answer" in press(app, "Count patients").error[0].value
    assert "Took metformin" not in str(app.get("plotly_chart")[0].proto.spec)   # 23 beside 20 would reveal 3


def test_small_dataset_is_refused(tmp_path, monkeypatch):
    app = open_app(tmp_path, monkeypatch, 5)
    assert app.metric[0].value == "Refused"
    assert app.warning[0].value == "Refused: fewer than 10 patients match."
    assert not app.get("plotly_chart")
    files = app.dataframe[0].value.set_index("File")
    assert files.loc["patients"].tolist() == ["Refused"] * 4
    assert set(app.dataframe[2].value["Rows"]) == {"Refused"}


def test_ten_patients_are_visible_in_answer_and_cleaning_table(tmp_path, monkeypatch):
    app = open_app(tmp_path, monkeypatch, 10)
    assert app.metric[0].value == "10 patients"
    files = app.dataframe[0].value.set_index("File")
    assert files.loc["patients", "Kept"] == 10


def test_no_dataset_yet(tmp_path, monkeypatch):
    monkeypatch.setenv("SAFECOHORT_DB", str(tmp_path / "none.db"))
    app = AppTest.from_file(APP, default_timeout=60).run()
    assert not app.exception and "no dataset" in app.info[0].value
