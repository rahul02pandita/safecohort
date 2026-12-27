from pathlib import Path

from streamlit.testing.v1 import AppTest

from clinical.pipeline import run
from clinical.sample import healthy_folder, write_folder

APP = str(Path(__file__).resolve().parent.parent / "app.py")


def open_app(tmp_path, monkeypatch, patients):
    write_folder(tmp_path / "in", healthy_folder(patients))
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
    assert text.count(": handled") == 5


def test_small_dataset_is_refused(tmp_path, monkeypatch):
    app = open_app(tmp_path, monkeypatch, 5)
    assert app.metric[0].value == "Refused"


def test_no_dataset_yet(tmp_path, monkeypatch):
    monkeypatch.setenv("SAFECOHORT_DB", str(tmp_path / "none.db"))
    app = AppTest.from_file(APP, default_timeout=60).run()
    assert not app.exception and "no dataset" in app.info[0].value
