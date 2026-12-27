"""Keeps count of every row that is rejected, removed, corrected or flagged."""
import pandas as pd

from .rules import REASONS


class RowLog:
    """Stores the file, row number and reason. It never stores the row's contents, because
    a rejected row can still hold a real patient ID or date."""

    def __init__(self):
        self.rows_in = {}
        self.rows_kept = {}
        self.normalized = []      # (file, what was changed, rows)
        self._parts = []

    def add(self, file, reason, index):
        if len(index):
            # The index counts data rows from 0. Row 1 is the first row under the header.
            self._parts.append(pd.DataFrame(
                {"file": file, "row_number": index + 1, "action": REASONS[reason][0], "reason": reason}))

    def add_without_row_number(self, file, reason, count):
        if count:
            self._parts.append(pd.DataFrame(
                {"file": file, "row_number": [None] * count, "action": REASONS[reason][0], "reason": reason}))

    def add_normalized(self, file, change, rows):
        self.normalized.append((file, change, int(rows)))

    def rows(self):
        if not self._parts:
            return pd.DataFrame(columns=["file", "row_number", "action", "reason"])
        return pd.concat([p.astype({"row_number": "Int64"}) for p in self._parts], ignore_index=True)

    def summary(self):
        """One line per file and reason."""
        counts = self.rows().groupby(["file", "action", "reason"]).size().reset_index(name="rows")
        counts["explanation"] = counts["reason"].map(lambda r: REASONS[r][1])
        return counts

    def file_counts(self):
        """Rows in = rows kept + rejected + removed. Raises if any row went missing silently."""
        rows = self.rows()
        out = []
        for file, total in self.rows_in.items():
            actions = rows[rows["file"] == file]["action"].value_counts()
            rejected, removed = int(actions.get("rejected", 0)), int(actions.get("removed", 0))
            kept = self.rows_kept[file]
            if total != kept + rejected + removed:
                raise RuntimeError(f"{file}: {total} rows in, but {kept + rejected + removed} accounted for")
            out.append((file, total, kept, rejected, removed))
        return pd.DataFrame(out, columns=["file", "rows_in", "rows_kept", "rows_rejected", "rows_removed"])
