"""Detection evaluation against synthetic ground truth.

PER-SAMPLE basis: a sample is positive in the truth if ANY injected fault alters it (truth mask); a method predicts
positive if it flags ANY sensor in that sample. Confusion matrix -> accuracy, precision, recall, F1, FPR.
PER-EVENT basis: a ground-truth fault event is detected if the method flags a sample within
[start, end + tolerance]; detection delay = (first such flag - event start) * dt. Predicted events (merged flag runs)
not overlapping any truth window (+ tolerance) count as false-positive events.
Undefined ratios (zero denominator) are reported as null, never invented. Without ground truth (e.g. uploaded data)
evaluation is marked unavailable.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from app.telemetry.anomaly_detection import runs


def _div(a, b):
    return None if b == 0 else a / b


def sample_metrics(truth: np.ndarray, pred: np.ndarray) -> dict:
    t, p = np.asarray(truth, bool), np.asarray(pred, bool)
    tp = int(np.sum(t & p))
    fp = int(np.sum(~t & p))
    fn = int(np.sum(t & ~p))
    tn = int(np.sum(~t & ~p))
    prec = _div(tp, tp + fp)
    rec = _div(tp, tp + fn)
    f1 = None if prec is None or rec is None or (prec + rec) == 0 else 2 * prec * rec / (prec + rec)
    return {"tp": tp, "fp": fp, "tn": tn, "fn": fn, "accuracy": _div(tp + tn, tp + tn + fp + fn),
            "precision": prec, "recall": rec, "f1": f1, "false_positive_rate": _div(fp, fp + tn),
            "confusion_matrix": [[tn, fp], [fn, tp]]}


def event_metrics(truth_events: pd.DataFrame, pred: np.ndarray, dt: float, tol: int, merge_gap: int = 5) -> dict:
    pred = np.asarray(pred, bool)
    n = len(pred)
    delays, detected, per_event = [], 0, []
    windows = []
    for _, e in truth_events.iterrows():
        a = int(e["start_index"])
        b = int(e.get("effect_end_index", e["end_index"])) + 1
        hi = min(n, b + tol)
        windows.append((a, hi))
        hits = np.flatnonzero(pred[a:hi])
        ok = len(hits) > 0
        detected += ok
        d = float(hits[0] * dt) if ok else None
        if ok:
            delays.append(d)
        per_event.append({"fault_code": e["fault_code"], "fault_type": e["fault_type"], "detected": bool(ok),
                          "delay_s": d})
    pred_runs = runs(pred, merge_gap)
    fp_events = sum(1 for a, b in pred_runs if not any(a < hi and b > lo for lo, hi in windows))
    tp_events = len(pred_runs) - fp_events
    n_truth = len(truth_events)
    return {"truth_events": n_truth, "detected_events": int(detected), "event_recall": _div(detected, n_truth),
            "predicted_events": len(pred_runs), "false_positive_events": fp_events,
            "event_precision": _div(tp_events, len(pred_runs)),
            "mean_detection_delay_s": float(np.mean(delays)) if delays else None,
            "median_detection_delay_s": float(np.median(delays)) if delays else None,
            "per_event": per_event, "tolerance_samples": tol}


def evaluate_methods(truth_mask: np.ndarray | None, truth_events: pd.DataFrame | None, preds: dict[str, np.ndarray],
                     dt: float, tol: int) -> dict:
    if truth_mask is None or truth_events is None:
        return {m: {"available": False, "note": "No ground truth available (uploaded or unlabelled telemetry)."}
                for m in preds}
    out = {}
    for m, p in preds.items():
        sm = sample_metrics(truth_mask, p)
        em = event_metrics(truth_events, p, dt, tol)
        note = None
        if not truth_mask.any():
            note = "No injected faults: recall/precision undefined; false-positive rate is the meaningful metric."
        out[m] = {"available": True, "per_sample": sm, "per_event": em, "note": note,
                  "basis": "per-sample (any sensor) and per-event"}
    return out
