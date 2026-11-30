import json
import random
import sqlite3
from contextlib import closing
from pathlib import Path

from claimscribe.config import CPT_REFERENCE, INSURANCE_DIR

DB_PATH = INSURANCE_DIR / "insurance.db"
SCHEMA_PATH = INSURANCE_DIR / "schema.sql"
SEED_PATH = INSURANCE_DIR / "seed.sql"


def build(path: Path = DB_PATH) -> Path:
    """Recreate the database from schema.sql, the CPT reference list, and seed.sql."""
    path.unlink(missing_ok=True)
    conn = sqlite3.connect(path)
    try:
        conn.executescript(SCHEMA_PATH.read_text(encoding="utf-8"))
        cpt_codes = json.loads(CPT_REFERENCE.read_text(encoding="utf-8"))
        conn.executemany(
            "INSERT INTO cpt_codes (code, category, description) VALUES (:code, :category, :description)",
            cpt_codes,
        )
        conn.executescript(SEED_PATH.read_text(encoding="utf-8"))

        missing = conn.execute(
            "SELECT code FROM cpt_codes WHERE code NOT IN (SELECT cpt_code FROM clinic_charges)"
        ).fetchall()
        if missing:
            raise ValueError(f"CPT codes without a clinic charge: {', '.join(row[0] for row in missing)}")
        conn.commit()
    finally:
        conn.close()
    return path


def connect() -> sqlite3.Connection:
    """Open the database read-only (the deployed file system is read-only)."""
    if not DB_PATH.exists():
        raise FileNotFoundError(f"{DB_PATH} not found. Build it from backend/ with: python -m claimscribe.insurance_db")
    conn = sqlite3.connect(f"{DB_PATH.as_uri()}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    return conn


def list_patient_ids() -> list[str]:
    with closing(connect()) as conn:
        return [row["patient_id"] for row in conn.execute("SELECT patient_id FROM patients ORDER BY patient_id")]


PATIENT_SCENARIOS = {
    "P001": "Fully covered, in network",
    "P002": "Secondary coverage on file",
    "P003": "Prior authorization on file for lab tests",
    "P004": "Prior authorization needed for lab tests, not on file",
    "P005": "In-office testing not covered",
    "P006": "Specimen collection bundled into other services",
    "P007": "Out of network, with out-of-network benefits",
    "P008": "Out of network, EPO with no out-of-network benefits",
}


def list_patients() -> list[dict]:
    """Patient profiles with their primary plan, for choosing who the visit is billed for."""
    with closing(connect()) as conn:
        rows = conn.execute(
            """
            SELECT p.patient_id, p.first_name || ' ' || p.last_name AS name, p.dob,
                   py.name AS payer, pl.plan_name AS plan, pl.plan_type, c.status AS coverage_status,
                   c.termination_date AS coverage_ends
            FROM patients p
            LEFT JOIN coverages c ON c.patient_id = p.patient_id AND c.priority = 'primary'
            LEFT JOIN plans pl ON pl.plan_id = c.plan_id
            LEFT JOIN payers py ON py.payer_id = pl.payer_id
            ORDER BY p.patient_id
            """
        ).fetchall()
    return [{**dict(row), "scenario": PATIENT_SCENARIOS.get(row["patient_id"])} for row in rows]


def pick_random_patient() -> str:
    return random.choice(list_patient_ids())


if __name__ == "__main__":
    built = build()
    with closing(connect()) as conn:
        counts = {
            table: conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
            for table in ("patients", "coverages", "plans", "payers", "cpt_codes", "plan_category_rules", "plan_code_rules")
        }
    print(f"Built {built}")
    for table, count in counts.items():
        print(f"  {table}: {count}")
