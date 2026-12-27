"""Step 1: read the four CSV files as plain text, without changing anything."""
import csv
from pathlib import Path

import pandas as pd

from .rules import COLUMNS, IDENTIFIER_COLUMNS


class InputError(Exception):
    """The data folder cannot be used at all."""


def numbered_rows(path):
    """Yield (row number, cells). Row 0 is the first row under the header, which comes first as -1.

    pandas hides some damage: it fills short rows with blanks, and one stray quote mark can
    swallow many lines into a single cell. So every line is checked here first."""
    csv.field_size_limit(100_000_000)
    with open(path, encoding="utf-8-sig", newline="") as f:
        reader = csv.reader(f, strict=True)
        number, last_line = -1, 0
        try:
            for cells in reader:
                if reader.line_num - last_line > 1:
                    raise csv.Error
                last_line = reader.line_num
                if cells:
                    yield number, cells
                    number += 1
        except csv.Error:
            raise InputError(f"{path.name} has a stray quote mark (\") at line {last_line + 1:,}. "
                             "Fix that line and run again.") from None
        except UnicodeDecodeError:
            raise InputError(f"{path.name} is not saved as UTF-8 text. Save it again as 'CSV UTF-8'.") from None


def read_rows(path):
    """Returns the good rows, and the numbers of rows with too many or too few columns."""
    rows = numbered_rows(path)
    _, header = next(rows, (None, None))
    if header is None:
        raise InputError(f"{path.name} is empty.")
    bad = [number for number, cells in rows if len(cells) != len(header)]
    if not bad:
        return pd.read_csv(path, dtype=str, keep_default_na=False, encoding="utf-8-sig"), pd.Index([])

    good = {number: cells for number, cells in numbered_rows(path) if number >= 0 and len(cells) == len(header)}
    return pd.DataFrame(list(good.values()), columns=header, index=list(good), dtype=str), pd.Index(bad)


def read_csv(folder, name, log):
    path = Path(folder) / f"{name}.csv"
    if not path.is_file():
        raise InputError(f"Missing file: {path}")
    frame, bad = read_rows(path)
    missing = [c for c in COLUMNS[name] if c not in frame]
    if missing:
        raise InputError(f"{name}.csv has no column named: {', '.join(missing)}")
    log.rows_in[name] = len(frame) + len(bad)
    log.add(name, "malformed_row", bad)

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
