"""Run the two demonstration qualification campaigns (healthy + degraded) into data/satqual.db.

Run:  .venv\\Scripts\\python scripts\\run_demo_campaign.py
Outcomes are whatever the simulation computes; nothing is forced.
"""
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app import create_app  # noqa: E402
from app.database.models import Campaign, QualificationResult  # noqa: E402
from app.extensions import db  # noqa: E402
from app.services.campaign_service import create_campaign  # noqa: E402
from app.services.simulation_manager import run_sync  # noqa: E402


def main():
    app = create_app()
    with app.app_context():
        last = None
        for scenario in ("healthy", "degraded"):
            c = create_campaign(f"Demo {scenario} qualification campaign", scenario, seed=42)
            print(f"Running {c.code} ({scenario}) ...")
            status = run_sync(c.id)
            c = db.session.get(Campaign, c.id)
            print(f"  status: {status}   Simulated Qualification Assessment: {c.qualification_status}")
            if status != "COMPLETED":
                print("  error:", c.error_message)
                continue
            for q in QualificationResult.query.filter_by(campaign_id=c.id).order_by(QualificationResult.criterion_id):
                print(f"    {q.criterion_id} {q.status:12} {q.description}: {q.value_text} (limit {q.operator} {q.limit_text} {q.unit})")
            last = c
        # Copy the latest campaign's qualification JSON to the documented deliverable location
        if last:
            src = ROOT / "results" / "campaigns" / last.code / "calculations" / "qualification_results.json"
            if src.exists():
                shutil.copy(src, ROOT / "results" / "calculations" / "qualification_results.json")
                print("Copied", src.relative_to(ROOT), "-> results/calculations/qualification_results.json")


if __name__ == "__main__":
    main()
