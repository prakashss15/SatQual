"""Member 2 database explorer: statistics, allow-listed table browsing, exports, schema, backup.

There is deliberately NO endpoint that executes SQL supplied by a client.
"""
import json
from pathlib import Path

from flask import Blueprint, Response, current_app, request

from app import ApiError
from app.api import ok
from app.database import repositories as repo
from app.database.export_service import query_export
from app.database.initialization import backup_database
from app.database.models import BROWSABLE
from app.extensions import db

bp = Blueprint("database", __name__, url_prefix="/api/database")


@bp.get("/statistics")
def statistics():
    return ok(repo.statistics())


@bp.get("/tables")
def tables():
    return ok(repo.table_list())


@bp.get("/records/<table>")
def records(table):
    if table not in BROWSABLE:
        raise ApiError(f"Table '{table}' is not browsable", 404, sorted(BROWSABLE))
    try:
        return ok(repo.browse(table, dict(request.args)))
    except ValueError as e:
        raise ApiError(f"Invalid filter: {e}", 400) from None


@bp.get("/export/<table>")
def export(table):
    fmt = request.args.get("format", "csv")
    if fmt not in ("csv", "json"):
        raise ApiError("format must be csv or json", 400)
    if table not in BROWSABLE:
        raise ApiError(f"Table '{table}' is not exportable", 404)
    try:
        data, mime, n = query_export(table, dict(request.args), fmt)
    except ValueError as e:
        raise ApiError(str(e), 413) from None
    return Response(data, mimetype=mime, headers={
        "Content-Disposition": f"attachment; filename={table}.{fmt}", "X-Record-Count": str(n)})


@bp.get("/schema")
def schema():
    """Mermaid ER diagram generated from the live SQLAlchemy metadata."""
    lines = ["erDiagram"]
    for name, model in BROWSABLE.items():
        lines.append(f"  {name} {{")
        for c in model.__table__.columns:
            key = " PK" if c.primary_key else (" FK" if c.foreign_keys else "")
            typ = str(c.type).split("(")[0].replace(" ", "_")
            lines.append(f"    {typ} {c.name}{key}")
        lines.append("  }")
    for name, model in BROWSABLE.items():
        for c in model.__table__.columns:
            for fk in c.foreign_keys:
                lines.append(f"  {fk.column.table.name} ||--o{{ {name} : \"{c.name}\"")
    return ok({"mermaid": "\n".join(dict.fromkeys(lines))})


@bp.post("/backup")
def backup():
    path = backup_database()
    return ok({"backup_file": path.name, "size_bytes": path.stat().st_size,
               "location": str(path.relative_to(Path(current_app.config["STORAGE_ROOT"])).as_posix())}, 201)


@bp.get("/performance")
def performance():
    """Latest measured insert/query benchmark (written by scripts/validate_project.py)."""
    p = Path(current_app.config["RESULTS_DIR"]) / "validation" / "db_performance.json"
    if not p.exists():
        return ok(None, note="No benchmark yet. Run: python scripts/validate_project.py")
    return ok(json.loads(p.read_text(encoding="utf-8")))


@bp.get("/integrity")
def integrity():
    r = db.session.execute(db.text("PRAGMA integrity_check")).scalar()
    fk = db.session.execute(db.text("PRAGMA foreign_key_check")).all()
    return ok({"integrity_check": r, "foreign_key_violations": len(fk)})
