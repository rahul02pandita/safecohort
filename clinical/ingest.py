"""Step 1: read the four CSV files as plain text, without changing anything."""
from pathlib import Path

import pandas as pd

from .rules import COLUMNS, IDENTIFIER_COLUMNS


class InputError(Exception):
    """The data folder cannot be used at all."""


def read_csv(folder, name, log):
    path = Path(folder) / f"{name}.csv"
    if not path.is_file():
        raise InputError(f"Missing file: {path}")
    options = dict(dtype=str, keep_default_na=False, encoding="utf-8-sig")
    header = pd.read_csv(path, nrows=0, **options).columns
    missing = [c for c in COLUMNS[name] if c not in header]
    if missing:
        raise InputError(f"{name}.csv has no column named: {', '.join(missing)}")

    broken = []
    try:
        frame = pd.read_csv(path, **options)
    except pd.errors.ParserError:
        # Some row has too many columns. Read again slowly, setting those rows aside.
        frame = pd.read_csv(path, engine="python", on_bad_lines=broken.append, **options)
    frame = frame.fillna("")
    log.rows_in[name] = len(frame) + len(broken)
    log.add_without_row_number(name, "malformed_row", len(broken))

    # Copies are judged on every original column, before any column is dropped.
    copies = frame.duplicated()
    log.add(name, "exact_copy", frame.index[copies])
    frame = frame[~copies]

    identifiers = set()
    if name == "patients":
        present = [c for c in IDENTIFIER_COLUMNS if c in frame]
        identifiers = {v.strip() for c in present for v in frame[c] if v.strip()}
        full_names = frame.get("FIRST", "") + " " + frame.get("LAST", "")
        identifiers |= {v.strip() for v in full_names if v.strip()} if len(frame) else set()
    frame = frame[COLUMNS[name]].apply(lambda column: column.str.strip())
    return frame, identifiers
