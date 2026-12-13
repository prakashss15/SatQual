"""Write docs/database_design.md (Mermaid ER diagram) and docs/data_dictionary.md from the SQLAlchemy models.

Run:  .venv\\Scripts\\python.exe scripts\\generate_db_docs.py
The documentation is generated from the code, so it always matches the real schema.
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.database.models import TABLE_DESCRIPTIONS  # noqa: E402
from app.extensions import db  # noqa: E402
import app.database.models  # noqa: E402,F401  (registers all tables)

DOCS = ROOT / "docs"


def mermaid() -> str:
    lines = ["erDiagram"]
    for t in db.metadata.sorted_tables:
        for fk in t.foreign_keys:
            lines.append(f"    {fk.column.table.name} ||--o{{ {t.name} : \"{fk.parent.name}\"")
    for t in db.metadata.sorted_tables:
        lines.append(f"    {t.name} {{")
        for c in t.columns:
            key = " PK" if c.primary_key else (" FK" if c.foreign_keys else "")
            typ = str(c.type).split("(")[0].replace(" ", "_")
            lines.append(f"        {typ} {c.name}{key}")
        lines.append("    }")
    return "\n".join(dict.fromkeys(lines))


def main():
    DOCS.mkdir(exist_ok=True)
    tables = db.metadata.sorted_tables
    design = ["# Database design (Member 2)", "",
              "SQLite file `data/satqual.db`. Every connection sets `foreign_keys=ON`, `journal_mode=WAL`, "
              "`busy_timeout=10000`, `synchronous=NORMAL`. The schema is created by the Alembic migration in "
              "`backend/migrations/` (`flask db upgrade`).", "",
              f"{len(tables)} tables. Generated from the models by `scripts/generate_db_docs.py`.", "",
              "## Entity-relationship diagram", "", "```mermaid", mermaid(), "```", "",
              "## Design rules", "",
              "- Raw telemetry is immutable; cleaned values live in `processed_telemetry`.",
              "- Each telemetry batch has a SHA-256 checksum; the same data cannot be ingested twice.",
              "- Deleting a campaign cascades to all its rows; reference tables (satellites, sensors) are RESTRICT.",
              "- CHECK constraints guard enumerations (status, severity, phase) and value ranges.",
              "- Vibration runs up to 20 000 samples are stored as rows; larger runs as compressed NPZ files "
              "(path + checksum in `vibration_runs`).",
              "- The API browses only an allow-list of tables with parameterised filters; no free-form SQL."]
    (DOCS / "database_design.md").write_text("\n".join(design) + "\n", encoding="utf-8")

    dd = ["# Data dictionary", "", "Generated from the SQLAlchemy models by `scripts/generate_db_docs.py`.", ""]
    for t in tables:
        dd += [f"## {t.name}", "", TABLE_DESCRIPTIONS.get(t.name, ""), "",
               "| Column | Type | Null | Key | Notes |", "|---|---|---|---|---|"]
        for c in t.columns:
            key = "PK" if c.primary_key else ", ".join(f"FK → {fk.column}" for fk in c.foreign_keys)
            dd.append(f"| {c.name} | {c.type} | {'yes' if c.nullable else 'no'} | {key} | {c.comment or ''} |")
        cks = [str(con.sqltext) for con in t.constraints if con.__class__.__name__ == "CheckConstraint"]
        if cks:
            dd += ["", "Checks: " + "; ".join(f"`{x}`" for x in cks)]
        dd.append("")
    (DOCS / "data_dictionary.md").write_text("\n".join(dd), encoding="utf-8")
    print("wrote docs/database_design.md and docs/data_dictionary.md")


if __name__ == "__main__":
    main()
