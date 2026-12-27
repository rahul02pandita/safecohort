"""Step 3: made-up IDs, date shifting, and a final check that nothing private got out."""
import hashlib
import hmac
import re
import secrets
from pathlib import Path

import numpy as np
import pandas as pd

MAX_SHIFT_DAYS = 365
SAFE_SHAPE = re.compile(r"^(?:[PE][0-9a-f]{16}|\d{4}-\d{2}-\d{2})$")  # our own IDs and dates


class PrivacyError(Exception):
    """Something that identifies a patient was found in the output."""


def load_or_create_key(path):
    """The key makes the IDs stable between runs. Anyone holding it could re-link patients,
    so it stays in a private folder that git ignores."""
    path = Path(path)
    if path.is_file():
        text = path.read_text(encoding="ascii", errors="replace").strip()
        if not re.fullmatch(r"[0-9a-fA-F]{64,}", text) or len(text) % 2:
            raise PrivacyError(f"The key file {path} is damaged. Restore it from a copy, "
                               "or delete it to start again with new made-up IDs.")
        return bytes.fromhex(text)
    path.parent.mkdir(parents=True, exist_ok=True)
    key = secrets.token_bytes(32)
    path.write_text(key.hex(), encoding="ascii")
    return key


def _digest(key, purpose, value):
    return hmac.new(key, f"{purpose}:{value}".encode(), hashlib.sha256).digest()


def made_up_ids(values, key, purpose, prefix):
    """The same real ID always gives the same made-up ID. Blank stays blank."""
    lookup = {v: f"{prefix}{_digest(key, purpose, v).hex()[:16]}" if v else "" for v in values.unique()}
    if len(set(lookup.values())) != len(lookup):
        raise PrivacyError("Two real IDs got the same made-up ID. Use a new key.")
    return values.map(lookup)


def shift_days(patient_ids, key):
    """One secret number of days per patient: 1 to 365, earlier or later."""
    def days(patient_id):
        number = int.from_bytes(_digest(key, "shift", patient_id)[:8], "big")
        size = number // 2 % MAX_SHIFT_DAYS + 1
        return size if number % 2 else -size
    return pd.Series({p: days(p) for p in patient_ids.unique()}, dtype="int64")


def shifted_text(dates, days):
    """Shift dates and write them as YYYY-MM-DD. Missing dates become None."""
    moved = (dates + pd.to_timedelta(days, unit="D")).to_numpy().astype("datetime64[D]")
    text = np.datetime_as_string(moved).astype(object)
    text[np.isnat(moved)] = None
    return text


def check_no_identifiers(connection, identifiers):
    """Compare every text cell in the finished database with every real identifier.

    This is a safety net behind the column list in rules.py. The message says where the
    problem is, but never repeats the private value."""
    exact = {i.casefold() for i in identifiers}
    # Long values with a digit (IDs, SSNs, addresses) are also searched for inside longer text.
    inside = {i for i in exact if len(i) >= 8 and any(c.isdigit() for c in i)}
    tables = [r[0] for r in connection.execute("SELECT name FROM sqlite_master WHERE type='table'")]
    cells = 0
    for table in tables:
        for column in [r[1] for r in connection.execute(f'PRAGMA table_info("{table}")')]:
            query = f'SELECT DISTINCT "{column}" FROM "{table}" WHERE typeof("{column}")=\'text\''
            for (value,) in connection.execute(query):
                cells += 1
                text = value.casefold()
                if text in exact or (not SAFE_SHAPE.match(value) and _contains_any(text, inside)):
                    raise PrivacyError(f"A real identifier was found in {table}.{column}. Output deleted.")
    return cells


def _contains_any(text, identifiers):
    words = re.findall(r"[\w'.-]+", text)
    longest = 6  # addresses have up to six words
    for size in range(1, longest + 1):
        for start in range(len(words) - size + 1):
            if " ".join(words[start:start + size]) in identifiers:
                return True
    return False
