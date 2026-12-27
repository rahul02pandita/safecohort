"""The query API. It answers with a count of patients, or refuses. It never returns records."""
import sqlite3
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path

MINIMUM = 10
COMPARE = {">": ">", ">=": ">=", "<": "<", "<=": "<="}

TYPE_2_DIABETES = "44054006"
HBA1C = "4548-4"


class QueryError(ValueError):
    """The question itself is not valid."""


@dataclass(frozen=True)
class Answer:
    count: int | None       # None when refused
    message: str

    @property
    def refused(self):
        return self.count is None


class ClinicalData:
    def __init__(self, database):
        self.path = Path(database).resolve()
        if not self.path.is_file():
            raise FileNotFoundError(f"No dataset at {self.path}. Run the pipeline first.")

    def _rows(self, sql, values=()):
        # Read-only, so a query can never change the dataset
        with closing(sqlite3.connect(f"{self.path.as_uri()}?mode=ro", uri=True)) as connection:
            return connection.execute(sql, values).fetchall()

    def count_patients(self, diagnosis=None, drug=None, lab=None, compare=">", value=None,
                       lab_after_drug_start=False, min_age_at_drug_start=None, sex=None):
        """Count patients who match every filter that is given.

        diagnosis: SNOMED code          drug: generic ingredient, e.g. "metformin"
        lab: LOINC code, used with compare and value (in the standard unit)
        """
        if diagnosis is None and drug is None and lab is None:
            raise QueryError("Choose a diagnosis, a drug or a lab test.")
        if drug is None and (lab_after_drug_start or min_age_at_drug_start is not None):
            raise QueryError("Choose a drug before using its start date.")
        if lab is None and (value is not None or lab_after_drug_start):
            raise QueryError("Choose a lab test before giving a value.")
        if lab is not None and (compare not in COMPARE or value is None):
            raise QueryError("A lab filter needs >, >=, < or <= and a number.")

        joins, where, values = [], [], []
        if drug is not None:
            # One row per patient: the first time they started this drug
            joins.append("""JOIN (
                SELECT m.patient_id, MIN(m.start_date) AS first_date, MIN(m.age) AS age
                FROM medication m JOIN drug_ingredient i ON i.drug = m.drug
                WHERE i.ingredient = ?
                GROUP BY m.patient_id) first_drug ON first_drug.patient_id = p.patient_id""")
            values.append(drug.strip().lower())
        if min_age_at_drug_start is not None:
            where.append("first_drug.age >= ?")
            values.append(int(min_age_at_drug_start))
        if diagnosis is not None:
            where.append("EXISTS (SELECT 1 FROM condition c WHERE c.patient_id = p.patient_id AND c.code = ?)")
            values.append(str(diagnosis).strip())
        if lab is not None:
            later = "AND l.date > first_drug.first_date" if lab_after_drug_start else ""
            where.append(f"""EXISTS (SELECT 1 FROM lab l WHERE l.patient_id = p.patient_id AND l.code = ?
                AND l.value {COMPARE[compare]} ? {later})""")
            values += [str(lab).strip(), float(value)]
        if sex is not None:
            where.append("p.sex = ?")
            values.append(sex)

        sql = f"SELECT COUNT(*) FROM patient p {' '.join(joins)} WHERE {' AND '.join(where) or '1'}"
        return self._protect(self._rows(sql, values)[0][0])

    @staticmethod
    def _protect(count):
        if count < MINIMUM:
            return Answer(None, f"Refused: fewer than {MINIMUM} patients match.")
        return Answer(count, f"{count:,} patients match.")

    def research_question(self):
        """Patients aged 18+ at first metformin, with type 2 diabetes, and an HbA1c above 5.7% on a later day."""
        return self.count_patients(diagnosis=TYPE_2_DIABETES, drug="metformin", min_age_at_drug_start=18,
                                   lab=HBA1C, compare=">", value=5.7, lab_after_drug_start=True)

    # Choices for the screen. Anything seen in fewer than 10 patients is left out,
    # because its presence in a list would already say that someone has it.
    def diagnoses(self):
        return self._rows("""SELECT code, MIN(name) FROM condition GROUP BY code
            HAVING COUNT(DISTINCT patient_id) >= ? ORDER BY 2""", (MINIMUM,))

    def drugs(self):
        return [r[0] for r in self._rows("""SELECT i.ingredient FROM medication m
            JOIN drug_ingredient i ON i.drug = m.drug GROUP BY i.ingredient
            HAVING COUNT(DISTINCT m.patient_id) >= ? ORDER BY 1""", (MINIMUM,))]

    def labs(self):
        # Count from the index first, then look up one name and unit per test. Much faster.
        return self._rows("""SELECT code,
                (SELECT name FROM lab n WHERE n.code = common.code LIMIT 1) AS name,
                (SELECT unit FROM lab u WHERE u.code = common.code LIMIT 1)
            FROM (SELECT code FROM lab WHERE value IS NOT NULL GROUP BY code
                  HAVING COUNT(DISTINCT patient_id) >= ?) common ORDER BY name""", (MINIMUM,))

    def _small_dataset(self):
        # Use the surviving patients, not the number of input lines (which can include copies).
        return self._rows("SELECT COUNT(*) FROM patient")[0][0] < MINIMUM

    def file_report(self):
        rows = self._rows("SELECT file, rows_in, rows_kept, rows_rejected, rows_removed FROM report_files")
        if not self._small_dataset():
            return rows
        # Hide related totals together: input minus rejected and removed would reveal kept.
        # A small file with one event per patient can repeat the same count.
        return [(file, None, None, None, None) if file == "patients" or kept < MINIMUM
                else (file, total, kept, rejected, removed)
                for file, total, kept, rejected, removed in rows]

    def reason_report(self):
        # A patient correction can count individuals. Event errors normally count rows.
        return self._rows("""SELECT file, action, reason,
                CASE WHEN (file = 'patients' OR ?) AND rows < ? THEN NULL ELSE rows END AS visible_rows,
                explanation FROM report_reasons ORDER BY action, visible_rows DESC""",
                          (self._small_dataset(), MINIMUM))

    def normalized_report(self):
        return self._rows("""SELECT file, change,
                CASE WHEN (file = 'patients' OR ?) AND rows < ? THEN NULL ELSE rows END
                FROM report_normalized WHERE rows > 0""", (self._small_dataset(), MINIMUM))
