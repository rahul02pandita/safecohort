"""Run everything with one command:  python run_pipeline.py --data <folder with the four CSV files>"""
import argparse
import sys
import time
from pathlib import Path

from clinical.ingest import InputError
from clinical.pipeline import run
from clinical.privacy import PrivacyError
from clinical.query import ClinicalData

HERE = Path(__file__).resolve().parent


def display_count(count):
    return "Refused" if count is None else f"{count:,}"


def main():
    parser = argparse.ArgumentParser(description="Turn raw patient CSV files into one clean, private dataset.")
    parser.add_argument("--data", required=True, help="folder with patients, conditions, medications and observations .csv")
    parser.add_argument("--out", default=HERE / "output", help="where to save clinical.db (default: output)")
    parser.add_argument("--key-file", default=HERE / "private" / "id.key", help="secret key, created if missing")
    args = parser.parse_args()

    started = time.perf_counter()
    try:
        run(args.data, args.out, args.key_file)
    except (InputError, PrivacyError) as error:
        sys.exit(f"Stopped: {error}")

    data = ClinicalData(Path(args.out) / "clinical.db")
    print(f"\n{'FILE':<14}{'ROWS IN':>11}{'KEPT':>11}{'REJECTED':>10}{'REMOVED':>9}")
    for file, *counts in data.file_report():
        total, kept, rejected, removed = map(display_count, counts)
        print(f"{file:<14}{total:>11}{kept:>11}{rejected:>10}{removed:>9}")
    print("\nROWS REJECTED, REMOVED, CORRECTED OR FLAGGED")
    for file, action, _, rows, explanation in data.reason_report():
        print(f"{display_count(rows):>9}  {action:<10}{file:<14}{explanation}")
    print("\nROWS PUT INTO ONE STANDARD FORM")
    for file, change, rows in data.normalized_report():
        print(f"{display_count(rows):>9}  {file:<14}{change}")
    print("\nRESEARCH QUESTION: patients aged 18+ at first metformin, with type 2 diabetes,")
    print(f"and an HbA1c above 5.7% on a later day.\nANSWER: {data.research_question().message}")
    print(f"\nFinished in {time.perf_counter() - started:.0f} seconds. Dataset: {data.path}")


if __name__ == "__main__":
    main()
