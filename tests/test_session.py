"""Answers that are safe alone but not together. All data here is invented."""
import pytest

from clinical.pipeline import run
from clinical.query import RESEARCH_QUESTION, ClinicalData, QueryError
from clinical.sample import healthy_folder, write_folder
from clinical.session import LINKED, ResearchSession

METFORMIN = dict(drug="metformin")


def above(value):
    return dict(lab="4548-4", compare=">", value=value)


@pytest.fixture
def ask(tmp_path):
    """Patients with the given HbA1c values. Odd-numbered patients are M, even are F."""
    def _ask(values, change=None):
        t = healthy_folder(len(values))
        for row, value in zip(t["observations"], values):
            row[5] = str(value)
        if change:
            change(t)
        write_folder(tmp_path / "in", t)
        run(tmp_path / "in", tmp_path, tmp_path / "id.key", say=lambda _: None)
        return ResearchSession(ClinicalData(tmp_path / "clinical.db"))
    return _ask


@pytest.mark.parametrize("gap", [1, 4, 9, 10])
@pytest.mark.parametrize("small_first", [True, False])
def test_two_allowed_counts_cannot_reveal_a_small_group(ask, gap, small_first):
    session = ask([6.0] * gap + [9.0] * 20)
    questions = [above(8), above(5)] if small_first else [above(5), above(8)]
    first, second = [session.count_patients(**q) for q in questions]
    assert first.count == (20 if small_first else 20 + gap)
    if gap < 10:
        assert second.count is None and second.message == LINKED
        assert session.data.count_patients(**questions[1]).count    # allowed when asked alone
    else:
        assert second.count


def test_the_published_research_answer_counts_as_an_earlier_answer(ask):
    session = ask([5.0] * 3 + [6.5] * 20)
    assert session.count_patients(**RESEARCH_QUESTION).count == 20
    assert session.count_patients(**METFORMIN).message == LINKED
    assert session.count_patients(**RESEARCH_QUESTION).count == 20      # asking again is harmless


@pytest.mark.parametrize("order", [("all", "F", "M"), ("F", "M", "all"), ("M", "all", "F")])
def test_three_answers_cannot_be_combined_either(ask, order):
    # 30 people: 14 F, 13 M and 3 unknown. The third answer would give away the 3.
    def three_unknown(t):
        for row in t["patients"][:3]:
            row[9] = ""
    session = ask([6.5] * 30, three_unknown)
    results = [session.count_patients(**METFORMIN, **({} if who == "all" else {"sex": who})) for who in order]
    assert [r.refused for r in results] == [False, False, True]
    assert results[2].message == LINKED


def test_adding_two_answers_cannot_replace_a_refused_one(ask):
    # Women + men would give the 30 that is refused beside 26.
    session = ask([6.0] * 4 + [9.0] * 26)
    assert session.count_patients(**above(8)).count == 26
    assert session.count_patients(**above(5)).message == LINKED
    assert session.count_patients(**above(5), sex="F").count == 15
    assert session.count_patients(**above(5), sex="M").message == LINKED


def test_overlapping_groups_and_large_gaps_are_allowed(ask):
    session = ask([6.0] * 15 + [9.0] * 25)
    assert session.count_patients(**above(5)).count == 40
    assert session.count_patients(**above(8)).count == 25
    assert session.count_patients(**METFORMIN).count == 40               # the same people as the first answer
    assert session.answers_given == 2


def test_a_refused_answer_is_not_remembered(ask):
    session = ask([6.0] * 4 + [9.0] * 20)
    assert session.count_patients(**above(5)).count == 24
    assert session.count_patients(**above(8)).refused
    assert session.count_patients(**above(9.5)).message == "Refused: fewer than 10 patients match."
    assert session.answers_given == 1


def test_sessions_are_separate_and_bad_filters_still_stop(ask):
    session = ask([6.0] * 4 + [9.0] * 20)
    session.count_patients(**above(5))
    assert ResearchSession(session.data).count_patients(**above(8)).count == 20
    with pytest.raises(QueryError):
        session.count_patients(lab="4548-4")
