"""Give the pipeline bad inputs on purpose and report how it responds."""
import tempfile
from pathlib import Path

from .pipeline import run
from .query import ClinicalData
from .rules import REASONS
from .sample import BAD_INPUTS, healthy_folder, write_folder


def run_bad_inputs():
    """Returns a list of dicts: test, input, response, answer_before, answer_after, passed."""
    results = []
    with tempfile.TemporaryDirectory() as temp:
        temp = Path(temp)

        def build(name, change=None):
            tables = healthy_folder()
            if change:
                change(tables)
            write_folder(temp / name / "in", tables)
            log = run(temp / name / "in", temp / name, temp / "id.key", say=lambda _: None)
            return log, ClinicalData(temp / name / "clinical.db")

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

        one = healthy.count_patients(diagnosis="44054006", drug="metformin", lab="4548-4", compare=">", value=6.6)
        results.append({
            "test": "Query built to single out one patient",
            "input": "Ask for diabetes + metformin + a very exact HbA1c limit, so almost nobody matches",
            "response": one.message, "answer_before": before.count, "answer_after": None, "passed": one.refused,
        })
    return results
