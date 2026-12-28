"""Step 3: made-up IDs, date shifting, and a final check that nothing private got out."""
import hashlib
import hmac
import re
import secrets
from pathlib import Path

import numpy as np
import pandas as pd

from .rules import IDENTIFIER_COLUMNS, NAME_COLUMNS

MAX_SHIFT_DAYS = 365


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


def _words(value):
    """Use the same words for 'Bell, MAY' and 'bell may'."""
    # Keep numbers like 2016-03-01 and 4548-4 together. Neither contains ID "4".
    return re.findall(r"\d+(?:[./-]\d+)+|[^\W_]+", value.casefold())


def _too_ordinary(words):
    """True for ID values that also appear in normal medical text, so a match proves nothing.

    Patient 2 is not "Type 2 diabetes", visit 860975 is not that drug code, and a passport
    recorded as "None" is not a passport. Without this, good data would be refused."""
    text = "".join(words)
    if text.isdigit():
        return len(text) < 9            # diagnosis and drug codes are often 6 to 8 digits
    return len(text) < 4 or (len(words) == 1 and text.isalpha())


# Check ambiguous IDs only after an explicit label. Capture the whole value so
# an ID of 4 does not match 40, a date or a code like 4548-4.
_LABELLED_ID = re.compile(
    r"\b(?:"
    r"(?:patient|visit|encounter|payer|member|medical record)[\s_-]*(?:id|identifier|number|no|(?=[:=#]))"
    r"|passport|licen[cs]e|ssn|mrn|id|identifier"
    r")(?:[\s_-]+(?:number|no|id))?"
    # Accept "ID is 4" and punctuation around the value, such as "ID: (4)".
    r"(?:\s+is\b)?\W+(\w+(?:[./-]\w+)*)"
)


class IdentifierIndex:
    """Keep ordinary single names separate from values we look for inside sentences."""
    def __init__(self):
        self.whole_names = set()
        self.labelled_ids = set()
        self.phrases = {}  # number of words -> set of phrases of that length

    def add_phrase(self, value):
        words = _words(value)
        if words:
            self.phrases.setdefault(len(words), set()).add(" ".join(words))

    def collect(self, file, frame):
        for column in IDENTIFIER_COLUMNS[file]:
            if column in frame:
                for value in frame[column].unique():
                    if not _too_ordinary(_words(value)):
                        self.add_phrase(value)
                    elif column not in ("ADDRESS", "BIRTHPLACE") and value.strip():
                        self.labelled_ids.add(value.strip().casefold())

        if file != "patients":
            return
        for column in NAME_COLUMNS:
            if column in frame:
                for name in frame[column].unique():
                    if any(c.isdigit() for c in name):
                        self.add_phrase(name)
                    else:
                        words = _words(name)
                        if words:
                            self.whole_names.add(" ".join(words))

        # Pair only names belonging to the same person, in either order.
        for surname in ("LAST", "MAIDEN"):
            if "FIRST" in frame and surname in frame:
                for first, last in zip(frame["FIRST"], frame[surname]):
                    if first.strip() and last.strip():
                        self.add_phrase(f"{first} {last}")
                        self.add_phrase(f"{last} {first}")

    def matches(self, value):
        if self.labelled_ids:
            for match in _LABELLED_ID.finditer(value.casefold()):
                if match.group(1) in self.labelled_ids:
                    return True
        words = _words(value)
        if " ".join(words) in self.whole_names:
            return True
        # Only full names, names with digits and other identifiers are checked inside sentences.
        for size, phrases in self.phrases.items():
            for start in range(len(words) - size + 1):
                if " ".join(words[start:start + size]) in phrases:
                    return True
        return False


def check_no_identifiers(connection, identifiers):
    """Report only the table and column, never the value that triggered the check."""
    tables = [r[0] for r in connection.execute("SELECT name FROM sqlite_master WHERE type='table'")]
    cells = 0
    for table in tables:
        for column in [r[1] for r in connection.execute(f'PRAGMA table_info("{table}")')]:
            query = f'SELECT DISTINCT "{column}" FROM "{table}" WHERE typeof("{column}")=\'text\''
            for (value,) in connection.execute(query):
                cells += 1
                if identifiers.matches(value):
                    raise PrivacyError(f"A real identifier was found in {table}.{column}. Draft discarded.")
    return cells
