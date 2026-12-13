"""Configurable educational qualification rule engine -> 'Simulated Qualification Assessment'.

Per criterion: PASS / FAIL / INCONCLUSIVE (missing, non-finite or invalid evidence).
Overall: FAIL if any required criterion fails; otherwise INCONCLUSIVE if any required criterion is inconclusive;
PASS only if every required criterion passes. This is NOT a flight certification.
"""
from __future__ import annotations

import math

TITLE = "Simulated Qualification Assessment"
DISCLAIMER = ("Software-based simulated assessment against educational limits. It does not certify flight readiness "
              "or compliance with any launch-provider or agency requirement.")


def _fmt(v):
    if isinstance(v, float):
        return f"{v:.4g}"
    return str(v)


def _compare(value, op, limit):
    if op == ">=":
        return value >= limit
    if op == "<=":
        return value <= limit
    if op == ">":
        return value > limit
    if op == "<":
        return value < limit
    if op == "==":
        return value == limit
    if op == "in":
        return value in limit
    raise ValueError(f"Unsupported operator {op}")


def evaluate(metrics: dict, criteria: list[dict]) -> dict:
    rows = []
    for c in criteria:
        value = metrics.get(c["metric"])
        status, why = None, ""
        if value is None:
            status, why = "INCONCLUSIVE", "Required evidence is missing"
        elif isinstance(value, float) and not math.isfinite(value):
            status, why = "INCONCLUSIVE", "Evidence is not a finite number"
        elif c["operator"] == "in" and value == "UNKNOWN":
            status, why = "INCONCLUSIVE", "Telemetry state UNKNOWN (insufficient or missing data)"
        else:
            ok = _compare(value, c["operator"], c["limit"])
            status = "PASS" if ok else "FAIL"
            why = (f"{_fmt(value)} {c['unit']} {'satisfies' if ok else 'violates'} {c['operator']} "
                   f"{_fmt(c['limit'])} {c['unit']}")
        rows.append({"criterion_id": c["id"], "description": c["description"], "metric": c["metric"],
                     "value": value, "limit": c["limit"], "unit": c["unit"], "operator": c["operator"],
                     "status": status, "required": bool(c.get("required", True)), "explanation": why,
                     "source": c.get("source", "Educational assumption")})
    req = [r for r in rows if r["required"]]
    if any(r["status"] == "FAIL" for r in req):
        overall = "FAIL"
    elif any(r["status"] == "INCONCLUSIVE" for r in req):
        overall = "INCONCLUSIVE"
    else:
        overall = "PASS"
    return {"title": TITLE, "overall": overall, "criteria": rows, "disclaimer": DISCLAIMER,
            "counts": {s: sum(r["status"] == s for r in rows) for s in ("PASS", "FAIL", "INCONCLUSIVE")}}
