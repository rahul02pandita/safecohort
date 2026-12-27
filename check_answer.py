"""Work out the research answer a second way, straight from the raw files with plain Python.
It shares no code with the pipeline, so the same answer from both is strong evidence.

    python check_answer.py --data <folder>
"""
import argparse
import csv
from pathlib import Path


# Keep this checker independent. Tests compare its threshold with the query API.
MINIMUM = 10


def rows(folder, name):
    with open(Path(folder) / f"{name}.csv", encoding="utf-8-sig", newline="") as f:
        yield from csv.DictReader(f)


def high_hba1c(row):
    """Check one raw result using the project's units and percentage limits."""
    unit = (row.get("UNITS") or "").strip()
    try:
        value = float(row["VALUE"])
    except (TypeError, ValueError):
        return False

    if unit == "mmol/mol":
        # IFCC to NGSP. Compare the full percentage before any display rounding.
        value = 0.09148 * value + 2.152
    elif unit != "%":
        return False

    return 5.7 < value <= 20.0


def answer(folder):
    csv.field_size_limit(10_000_000)
    birth = {r["Id"]: r["BIRTHDATE"] for r in rows(folder, "patients")}
    diabetes = {r["PATIENT"] for r in rows(folder, "conditions") if r["CODE"] == "44054006"}
    first = {}
    for r in rows(folder, "medications"):
        if "metformin" in r["DESCRIPTION"].lower():
            day = r["START"][:10]
            first[r["PATIENT"]] = min(day, first.get(r["PATIENT"], day))
    # Adult if the 18th birthday is on or before the first metformin day. Text dates compare correctly.
    adults = {p for p, day in first.items() if f"{int(birth[p][:4]) + 18}{birth[p][4:]}" <= day}
    group = adults & diabetes
    matches = {
        r["PATIENT"] for r in rows(folder, "observations")
        if r["CODE"] == "4548-4" and r["PATIENT"] in group
        and r["DATE"][:10] > first[r["PATIENT"]] and high_hba1c(r)
    }
    return len(matches) if len(matches) >= MINIMUM else None


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--data", required=True)
    count = answer(parser.parse_args().data)
    if count is None:
        print(f"Refused: fewer than {MINIMUM} patients match.")
    else:
        print("Answer worked out directly from the raw files:", count)


if __name__ == "__main__":
    main()
