"""Reports and dataset downloads. Files are looked up through report_metadata (never from client paths)."""
import io

from flask import Blueprint, send_file

from app import ApiError
from app.api import ok
from app.database import repositories as repo
from app.database.archive_service import abs_path, storage_root
from app.database.export_service import build_zip
from app.database.models import ReportMetadata
from app.utils.files import sha256_file

bp = Blueprint("reports", __name__, url_prefix="/api")


def _campaign(cid):
    c = repo.get_campaign(cid)
    if c is None:
        raise ApiError("Campaign not found", 404)
    return c


def _send(art: ReportMetadata):
    p = abs_path(art.file_path)
    if not p.exists():
        raise ApiError("File missing on disk", 410)
    if sha256_file(p) != art.checksum:
        raise ApiError("File checksum mismatch (file changed after generation)", 409)
    return send_file(p, as_attachment=True, download_name=p.name)


@bp.get("/reports/<cid>")
def report(cid):
    c = _campaign(cid)
    art = ReportMetadata.query.filter_by(campaign_id=c.id, artifact_key="report_pdf").first()
    if art is None:
        raise ApiError("No PDF report for this campaign (campaign not completed?)", 404)
    return _send(art)


@bp.get("/reports/<cid>/artifacts")
def artifacts(cid):
    c = _campaign(cid)
    return ok([a.to_dict() for a in ReportMetadata.query.filter_by(campaign_id=c.id).order_by(ReportMetadata.id)])


@bp.get("/reports/<cid>/files/<key>")
def artifact_file(cid, key):
    c = _campaign(cid)
    art = ReportMetadata.query.filter_by(campaign_id=c.id, artifact_key=key).first()
    if art is None:
        raise ApiError("Artifact not found", 404)
    return _send(art)


@bp.get("/exports/<cid>")
def export_zip(cid):
    c = _campaign(cid)
    if c.status != "COMPLETED":
        raise ApiError("Campaign not completed", 409)
    data = build_zip(c, storage_root())
    return send_file(io.BytesIO(data), mimetype="application/zip", as_attachment=True,
                     download_name=f"{c.code}_export.zip")
