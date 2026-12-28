"""Give the pipeline bad inputs on purpose and report how it responds."""
import tempfile
from pathlib import Path

from .pipeline import run
from .query import MINIMUM, RESEARCH_QUESTION, ClinicalData
from .rules import REASONS
from .sample import BAD_INPUTS, hba1c, healthy_folder, write_folder
from .session import ResearchSession

PATIENTS = MINIMUM + 2  # just enough people for the research question to be answered


def run_bad_inputs():
    """Returns a list of dicts: test, input, response, answer_before, answer_after, passed."""
    results = []
    with tempfile.TemporaryDirectory() as temp:
        temp = Path(temp)

        def build(name, change=None):
            tables = healthy_folder(PATIENTS)
            if change:
                change(tables)
            write_folder(temp / name / "in", tables)
            log = run(temp / name / "in", temp / name, temp / "id.key", say=lambda _: None)
            return log, ClinicalData(temp / name / "clinical.db")

        def single_high_result(tables):
            # Replace a result rather than adding another test for the same person.
            tables["observations"][0] = hba1c(1, value="8.2")

        _, healthy = build("healthy")
        before = healthy.research_question()
        for number, (title, what, change, reason) in enumerate(BAD_INPUTS):
            log, data = build(str(number), change)
            seen = log.rows()
            hit = seen[seen["reason"] == reason]
            action, explanation = REASONS[reason]
            after = data.research_question()
            # Only the wrong-unit patient is a real extra match. The other rows must change nothing.
            expected = before.count + (reason == "unit_converted")
            results.append({
                "test": title, "input": what,
                "response": f"{action.capitalize()} {len(hit)} row: {explanation}" if len(hit) else "Not noticed",
                "answer_before": before.count, "answer_after": after.count,
                "passed": len(hit) == 1 and len(seen) == 1 and after.count == expected,
            })

        _, sample = build("single", single_high_result)
        filters = dict(diagnosis="44054006", drug="metformin", lab="4548-4", value=8.0)
        # Each invented patient has one result. Verify the split using only allowed counts.
        total = sample.research_question()
        lower = sample.count_patients(**filters, compare="<=")
        higher = sample.count_patients(**filters, compare=">")
        results.append({
            "test": "Query built to single out one patient",
            "input": "Count patients with diabetes, metformin and HbA1c above 8%.",
            "response": higher.message, "answer_before": None, "answer_after": None,
            "passed": total.count == PATIENTS and lower.count == PATIENTS - 1 and higher.refused,
        })

        # The same person, reached another way: two allowed counts that differ by one.
        session = ResearchSession(sample)
        first = session.count_patients(**RESEARCH_QUESTION)
        second = session.count_patients(**filters, compare="<=")
        results.append({
            "test": "Two safe questions that together single out one patient",
            "input": "First ask for the research answer. Then count patients with HbA1c of 8% or less.",
            "response": f"First: {first.message} Second: {second.message}",
            "answer_before": None, "answer_after": None,
            "passed": first.count == PATIENTS and lower.count == PATIENTS - 1 and second.refused,
        })
    return results
