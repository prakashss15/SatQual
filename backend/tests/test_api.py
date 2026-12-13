"""Flask API tests (valid / invalid requests, persistence, upload, export) and one full end-to-end campaign."""
import io
import time

import pandas as pd

from app.services.simulation_manager import run_sync


def test_health_and_overview(client):
    r = client.get("/api/health")
    assert r.status_code == 200 and r.json["data"]["database"] == "connected"
    r = client.get("/api/overview")
    assert r.status_code == 200 and r.json["data"]["satellite"]["id"] == "SAT-001"


def test_satellite_crud_and_validation(client):
    r = client.post("/api/satellites", json={"id": "SAT-002", "name": "Two", "target_mass_kg": 4})
    assert r.status_code == 201
    assert client.post("/api/satellites", json={"id": "SAT-002", "name": "x", "target_mass_kg": 4}).status_code == 409
    assert client.post("/api/satellites", json={"id": "bad id", "name": "x", "target_mass_kg": -1}).status_code == 422
    r = client.put("/api/satellites/SAT-002", json={"config_overrides": {"geometry": {"rail": {"side_m": 0.2}}}})
    assert r.status_code == 422          # rails would not fit the envelope


def test_telemetry_generate_process_detect(client):
    r = client.post("/api/telemetry/generate", json={"n_samples": 1500, "seed": 3, "faults": [
        {"fault_type": "obc_overheating", "start_index": 600, "duration_samples": 300, "severity": "critical"}]})
    assert r.status_code == 201, r.json
    cid = r.json["data"]["campaign"]["id"]
    assert r.json["data"]["analysis"]["functional"]["status"] == "CRITICAL"
    r = client.get(f"/api/telemetry?campaign_id={cid}&sensors=obc_temp&max_points=300")
    assert r.status_code == 200 and r.json["data"]["n_returned"] <= 300
    assert client.post("/api/anomalies/detect", json={"campaign_id": cid}).status_code == 200
    r = client.get(f"/api/anomalies?campaign_id={cid}&severity=CRITICAL")
    assert r.json["data"]["total"] >= 1
    ev = client.get(f"/api/anomalies/evaluation?campaign_id={cid}").json["data"]["evaluations"]
    assert any(e["method"] == "threshold" and e["available"] for e in ev)
    st = client.get(f"/api/telemetry/statistics?campaign_id={cid}").json["data"]
    assert len(st["sensors"]) == 11


def test_invalid_requests(client):
    assert client.post("/api/telemetry/generate", json={"n_samples": 5}).status_code == 422
    assert client.post("/api/telemetry/generate", json={"faults": [
        {"fault_type": "nope", "start_index": 1, "duration_samples": 2}]}).status_code == 422
    assert client.post("/api/telemetry/process", json={"campaign_id": 999}).status_code == 404
    assert client.get("/api/database/records/sqlite_master").status_code == 404
    assert client.post("/api/vibration/sine-sweep", json={"f_start_hz": 500, "f_end_hz": 100}).status_code == 422
    assert client.post("/api/campaigns", json={"name": ""}).status_code == 422


def test_csv_upload(client):
    ts = pd.date_range("2026-01-01", periods=400, freq="1s", tz="UTC")
    df = pd.DataFrame({"timestamp": ts.strftime("%Y-%m-%dT%H:%M:%SZ"), "battery_temp": 20.0,
                       "battery_voltage": 7.8, "obc_temp": 25.0})
    data = {"file": (io.BytesIO(df.to_csv(index=False).encode()), "t.csv"), "scenario": "ground"}
    r = client.post("/api/telemetry/upload", data=data, content_type="multipart/form-data")
    assert r.status_code == 201, r.json
    d = r.json["data"]
    assert d["campaign"]["data_source"] == "uploaded" and len(d["sensors_missing"]) == 8
    assert d["analysis"]["evaluation"]["threshold"]["available"] is False
    bad = {"file": (io.BytesIO(b"a,b\n1,2\n"), "t.csv")}
    assert client.post("/api/telemetry/upload", data=bad, content_type="multipart/form-data").status_code == 422


def test_structural_and_vibration_endpoints(client):
    r = client.post("/api/structural/calculate", json={})
    assert r.status_code == 200 and r.json["data"]["mass"]["total_mass_kg"] > 3
    r = client.post("/api/structural/modal", json={"stiffness_factor": 0.9})
    assert r.status_code == 200 and len(r.json["data"]["modes"]) == 6
    assert client.post("/api/vibration/free", json={}).status_code == 200
    r = client.post("/api/vibration/random", json={"duration_s": 1.0})
    assert r.status_code == 200 and r.json["data"]["summary"]["input_rms_error_pct"] < 1


def test_end_to_end_campaign(app, client):
    r = client.post("/api/campaigns", json={"name": "E2E", "scenario": "degraded", "n_samples": 1500, "run": False})
    assert r.status_code == 201
    cid = r.json["data"]["id"]
    with app.app_context():
        assert run_sync(cid) == "COMPLETED"
    st = client.get(f"/api/campaigns/{cid}/status").json["data"]
    assert st["status"] == "COMPLETED" and all(s["status"] == "COMPLETED" for s in st["stages"])
    res = client.get(f"/api/campaigns/{cid}/results").json["data"]
    assert res["campaign"]["qualification_status"] == "FAIL"          # degraded: shift -10.6 % > 5 %
    q = {x["criterion_id"]: x["status"] for x in res["qualification"]}
    assert q["QC-06"] == "FAIL" and q["QC-01"] == "PASS"
    assert client.get(f"/api/reports/{cid}").status_code == 200
    z = client.get(f"/api/exports/{cid}")
    assert z.status_code == 200 and z.data[:2] == b"PK"
    s = client.get(f"/api/campaigns/{cid}/series/sine_sweep").json["data"]
    assert "transmissibility_pre" in s["columns"]
    # historical retrieval through the database explorer
    assert client.get(f"/api/database/records/qualification_results?campaign_id={cid}").json["data"]["total"] == 9
    assert client.post(f"/api/campaigns/{cid}/run").status_code == 409   # completed campaigns cannot re-run


def test_background_execution(app, client):
    r = client.post("/api/campaigns", json={"name": "bg", "scenario": "healthy", "n_samples": 600, "run": True})
    cid = r.json["data"]["id"]
    for _ in range(240):
        s = client.get(f"/api/campaigns/{cid}/status").json["data"]["status"]
        if s in ("COMPLETED", "FAILED"):
            break
        time.sleep(0.5)
    assert s == "COMPLETED"
