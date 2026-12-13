"""Bounded local background executor for campaigns.

* At most MAX_CONCURRENT_JOBS campaigns execute at once; at most MAX_QUEUED wait.
* Each worker runs inside its OWN application context, so Flask-SQLAlchemy gives it its own scoped session; the
  session is removed when the job ends. Request-scoped sessions are never shared with workers.
* Job state is persistent (campaigns.status); campaigns left RUNNING by a crash are marked INTERRUPTED on startup.
* run.py disables the Werkzeug reloader so jobs are never started twice.
"""
from __future__ import annotations

import threading
from concurrent.futures import Future, ThreadPoolExecutor

from app.extensions import db

MAX_QUEUED = 4
_lock = threading.Lock()
_executor: ThreadPoolExecutor | None = None
_jobs: dict[int, Future] = {}


def _get_executor(app) -> ThreadPoolExecutor:
    global _executor
    if _executor is None:
        _executor = ThreadPoolExecutor(max_workers=max(1, int(app.config.get("MAX_CONCURRENT_JOBS", 1))),
                                       thread_name_prefix="satqual-job")
    return _executor


def active_jobs() -> list[int]:
    with _lock:
        return [cid for cid, f in _jobs.items() if not f.done()]


def submit_campaign(app, campaign_id: int) -> None:
    from app.database.models import Campaign
    with _lock:
        live = [cid for cid, f in _jobs.items() if not f.done()]
        if campaign_id in live:
            raise RuntimeError("Campaign is already queued or running")
        if len(live) >= MAX_QUEUED:
            raise OverflowError(f"Too many queued simulations ({len(live)}); wait for running campaigns to finish")
        c = db.session.get(Campaign, campaign_id)
        if c is None:
            raise LookupError("Campaign not found")
        if c.status in ("RUNNING", "COMPLETED"):
            raise RuntimeError(f"Campaign status is {c.status}; create a new campaign to run again")
        c.status, c.error_message, c.current_stage, c.progress_pct, c.stage_index = "PENDING", None, "Queued", 0.0, 0
        db.session.commit()
        _jobs[campaign_id] = _get_executor(app).submit(_work, app, campaign_id)


def _work(app, campaign_id: int) -> str:
    from app.services.campaign_service import CampaignRunner
    with app.app_context():
        try:
            return CampaignRunner(campaign_id).run()
        except Exception:  # noqa: BLE001 - recorded; runner already persisted stage failures
            app.logger.exception("Campaign %s worker crashed", campaign_id)
            from app.database.models import Campaign
            from app.utils.serialization import utcnow
            db.session.rollback()
            c = db.session.get(Campaign, campaign_id)
            if c and c.status in ("PENDING", "RUNNING"):
                c.status, c.finished_at = "FAILED", utcnow()
                c.error_message = (c.error_message or "") + " Worker crashed; see server log."
                db.session.commit()
            return "FAILED"
        finally:
            db.session.remove()


def run_sync(campaign_id: int) -> str:
    """Synchronous execution (scripts / tests) inside the caller's application context."""
    from app.services.campaign_service import CampaignRunner
    return CampaignRunner(campaign_id).run()
