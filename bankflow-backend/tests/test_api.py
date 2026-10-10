import io
import json
import time

import pytest

import make_sample_files as gen

CSV_HEADER = "transaction_id,account_number,amount,currency,transaction_timestamp,transaction_type\n"


def csv_file(name, rows=3, extra=""):
    body = CSV_HEADER + "".join(
        f"{name}-{i},123456789{i},{10 + i}.50,USD,2026-09-01T10:00:0{i}+00:00,credit\n" for i in range(rows)) + extra
    return ("files", (f"{name}.csv", body.encode(), "text/csv"))


def wait_done(client, headers, batch_id, timeout=30):
    end = time.time() + timeout
    while time.time() < end:
        b = client.get(f"/api/batches/{batch_id}", headers=headers).json()
        if all(f["status"] in {"completed", "completed_with_warnings", "failed", "quarantined"} for f in b["files"]):
            return b
        time.sleep(0.1)
    pytest.fail("processing timed out")


# ---------------------------------------------------------------- auth
def test_login_contract(client):
    r = client.post("/api/auth/login", json={"email": "ADMIN@bankflow.demo", "password": "test-password"})
    assert r.status_code == 200
    body = r.json()
    assert body["token_type"] == "bearer" and body["user"]["role"] == "administrator"
    assert set(body["user"]) == {"id", "name", "email", "role"}


def test_login_wrong_password(client):
    r = client.post("/api/auth/login", json={"email": "admin@bankflow.demo", "password": "nope"})
    assert r.status_code == 401 and r.json()["error"]["code"] == "UNAUTHORIZED"


def test_me_and_401(client, admin):
    assert client.get("/api/auth/me", headers=admin).json()["email"] == "admin@bankflow.demo"
    assert client.get("/api/auth/me").status_code == 401
    assert client.get("/api/auth/me", headers={"Authorization": "Bearer garbage"}).status_code == 401


def test_validation_error_envelope(client):
    r = client.post("/api/auth/login", json={"email": "x"})
    assert r.status_code == 422 and r.json()["error"]["code"] == "VALIDATION_ERROR"


def test_cors_allows_frontend(client):
    r = client.options("/api/auth/login", headers={"Origin": "http://localhost:5173",
                                                   "Access-Control-Request-Method": "POST",
                                                   "Access-Control-Request-Headers": "authorization,content-type"})
    assert r.headers["access-control-allow-origin"] == "http://localhost:5173"


# ---------------------------------------------------------------- RBAC & upload rules
def test_viewer_cannot_upload(client, viewer):
    assert client.post("/api/batches", headers=viewer, files=[csv_file("v")]).status_code == 403


def test_viewer_cannot_see_audit_but_operator_can(client, viewer, operator):
    assert client.get("/api/audit-logs", headers=viewer).status_code == 403
    assert client.get("/api/audit-logs", headers=operator).status_code == 200


def test_settings_admin_only(client, operator, admin):
    assert client.put("/api/settings", headers=operator, json={"max_retries": 2}).status_code == 403
    assert client.put("/api/settings", headers=admin, json={"max_retries": 3}).json()["max_retries"] == 3


def test_max_five_files(client, operator):
    r = client.post("/api/batches", headers=operator, files=[csv_file(f"f{i}") for i in range(6)])
    assert r.status_code == 400 and "at most 5" in r.json()["error"]["message"]


def test_rejects_bad_extension_and_binary(client, operator):
    r = client.post("/api/batches", headers=operator, files=[("files", ("evil.exe", b"MZ", "application/octet-stream"))])
    assert r.status_code == 400
    r = client.post("/api/batches", headers=operator, files=[("files", ("x.csv", b"a,b\n\x00\x01", "text/csv"))])
    assert r.status_code == 400
    r = client.post("/api/batches", headers=operator, files=[("files", ("x.xlsx", b"not a zip", "application/octet-stream"))])
    assert r.status_code == 400


def test_rejects_oversize_and_empty_and_dupes(client, operator):
    big = ("files", ("big.csv", b"a" * (1024 * 1024 + 10), "text/csv"))
    assert client.post("/api/batches", headers=operator, files=[big]).status_code == 413
    assert client.post("/api/batches", headers=operator, files=[("files", ("e.csv", b"", "text/csv"))]).status_code == 400
    dup = csv_file("same")
    assert client.post("/api/batches", headers=operator, files=[dup, dup]).status_code == 400


def test_path_traversal_filename_is_neutralised(client, operator):
    f = ("files", ("../../etc/passwd.csv", (CSV_HEADER + "T1,1234567890,5,USD,2026-09-01T10:00:00+00:00,credit\n").encode(), "text/csv"))
    r = client.post("/api/batches", headers=operator, files=[f])
    assert r.status_code == 201
    assert r.json()["files"][0]["original_filename"] == "passwd.csv"
    wait_done(client, operator, r.json()["id"])


# ---------------------------------------------------------------- pipeline
def test_clean_file_completes(client, operator):
    r = client.post("/api/batches", headers=operator, files=[csv_file("clean", rows=5)])
    assert r.status_code == 201, r.text
    b = wait_done(client, operator, r.json()["id"])
    f = b["files"][0]
    assert f["status"] == "completed" and f["progress_percentage"] == 100
    assert f["total_records"] == 5 and f["valid_record_count"] == 5 and f["rejected_record_count"] == 0
    assert f["predicted_duration_seconds"] is not None and f["actual_duration_seconds"] is not None
    assert b["status"] == "completed" and b["submitted_by"] == "Demo Operator"


def test_five_file_batch_with_mixed_outcomes_is_concurrent(client, operator, tmp_path):
    gen.main(tmp_path)
    names = ["branch_a_transactions.csv", "branch_b_transactions.json", "branch_c_transactions.xlsx", "bad_schema.csv", "corrupt.json"]
    files = [("files", (n, (tmp_path / n).read_bytes(), "application/octet-stream")) for n in names]
    r = client.post("/api/batches", headers=operator, files=files)
    assert r.status_code == 201, r.text
    assert r.json()["file_count"] == 5
    b = wait_done(client, operator, r.json()["id"], timeout=60)
    by = {f["original_filename"]: f for f in b["files"]}
    assert by["branch_a_transactions.csv"]["status"] == "completed_with_warnings"
    assert by["branch_a_transactions.csv"]["rejected_record_count"] >= 8
    assert by["branch_a_transactions.csv"]["anomaly_count"] >= 1
    assert by["branch_b_transactions.json"]["status"] == "completed"
    assert by["branch_c_transactions.xlsx"]["status"] == "completed_with_warnings"
    assert by["bad_schema.csv"]["status"] == "quarantined" and by["bad_schema.csv"]["can_retry"] is False
    assert by["corrupt.json"]["status"] == "failed" and "could not be read" in by["corrupt.json"]["error_summary"]
    assert b["status"] == "completed_with_errors"


def test_validation_report_and_masking(client, operator, tmp_path):
    gen.main(tmp_path)
    p = tmp_path / "branch_a_transactions.csv"
    r = client.post("/api/batches", headers=operator, files=[("files", (p.name, p.read_bytes(), "text/csv"))])
    b = wait_done(client, operator, r.json()["id"])
    fid = b["files"][0]["id"]

    errs = client.get(f"/api/validation/errors?file_id={fid}&page_size=200", headers=operator).json()
    assert errs["total"] >= 8 and errs["items"][0]["filename"] == "branch_a_transactions.csv"
    acct = [e for e in errs["items"] if e["field_name"] == "account_number"]
    assert acct and all("1234" not in (e["original_value"] or "") for e in acct)  # masked in the API
    tx = client.get(f"/api/files/{fid}/transactions?page_size=5", headers=operator).json()
    assert all(t["account_reference"].startswith("XXXX") for t in tx["items"])
    assert all(isinstance(t["amount"], str) for t in tx["items"])  # money is a string

    bad = client.get(f"/api/files/{fid}/transactions?validation_status=rejected", headers=operator).json()
    assert bad["total"] == client.get(f"/api/files/{fid}", headers=operator).json()["rejected_record_count"]

    csv_resp = client.get(f"/api/validation/errors/export?file_id={fid}", headers=operator)
    assert csv_resp.status_code == 200 and csv_resp.text.startswith("file,scope")


def test_correction_approve_edit_reject_flow(client, operator, viewer, tmp_path):
    gen.main(tmp_path)
    p = tmp_path / "branch_a_transactions.csv"
    r = client.post("/api/batches", headers=operator, files=[("files", (p.name, p.read_bytes(), "text/csv"))])
    b = wait_done(client, operator, r.json()["id"])
    f0 = b["files"][0]
    fid = f0["id"]
    cors = client.get(f"/api/corrections?file_id={fid}&status=pending&page_size=100", headers=operator).json()
    assert cors["total"] >= 5
    by_method = {c["method"] for c in cors["items"]}
    assert {"format_normalization", "reference_lookup", "fuzzy_match"} <= by_method

    # viewer may not review
    assert client.post(f"/api/corrections/{cors['items'][0]['id']}/approve", headers=viewer).status_code == 403

    # approve a currency fix: row becomes valid, counts move
    cur = next(c for c in cors["items"] if c["field_name"] == "currency" and c["suggested_value"] == "USD")
    ok = client.post(f"/api/corrections/{cur['id']}/approve", headers=operator)
    assert ok.status_code == 200 and ok.json()["status"] == "approved" and ok.json()["reviewed_by"] == "Demo Operator"
    f1 = client.get(f"/api/files/{fid}", headers=operator).json()
    assert f1["valid_record_count"] == f0["valid_record_count"] + 1
    assert f1["rejected_record_count"] == f0["rejected_record_count"] - 1
    # cannot approve twice
    assert client.post(f"/api/corrections/{cur['id']}/approve", headers=operator).status_code == 409

    # an edit that is still invalid is refused
    other = next(c for c in cors["items"] if c["field_name"] == "transaction_type")
    bad = client.post(f"/api/corrections/{other['id']}/approve", headers=operator, json={"value": "not-a-type"})
    assert bad.status_code == 422
    good = client.post(f"/api/corrections/{other['id']}/approve", headers=operator, json={"value": "credit"})
    assert good.status_code == 200 and good.json()["method"] == "manual"

    # reject
    amt = next(c for c in cors["items"] if c["field_name"] == "amount")
    rej = client.post(f"/api/corrections/{amt['id']}/reject", headers=operator)
    assert rej.json()["status"] == "rejected"

    # audit trail captured
    audit = client.get("/api/audit-logs?entity_type=correction", headers=operator).json()
    assert {a["action"] for a in audit["items"]} >= {"correction.approved", "correction.rejected"}


def test_anomaly_review(client, operator, viewer):
    items = client.get("/api/anomalies?page_size=5", headers=viewer).json()["items"]
    assert items, "earlier tests should have produced anomalies"
    a = items[0]
    assert client.patch(f"/api/anomalies/{a['id']}", headers=viewer, json={"review_status": "dismissed"}).status_code == 403
    r = client.patch(f"/api/anomalies/{a['id']}", headers=operator, json={"review_status": "escalated"})
    assert r.json()["review_status"] == "escalated"


def test_dashboard_and_analytics(client, viewer):
    s = client.get("/api/dashboard/summary", headers=viewer).json()
    assert s["files_processed"] >= 1 and 0 <= s["success_rate"] <= 100 and s["rejected_records"] > 0
    assert len(client.get("/api/analytics/throughput?days=7", headers=viewer).json()) == 7
    assert client.get("/api/analytics/durations", headers=viewer).status_code == 200
    assert client.get("/api/analytics/errors", headers=viewer).json()["by_code"]
    models = {m["model_name"]: m for m in client.get("/api/ai/models", headers=viewer).json()}
    assert set(models) == {"processing_time", "anomaly_detection", "failure_prediction"}
    assert models["failure_prediction"]["status"] == "unavailable"


def test_file_listing_filters_and_sort(client, viewer):
    r = client.get("/api/files?status=quarantined,failed&sort=-uploaded_at", headers=viewer).json()
    assert r["total"] >= 2 and all(i["status"] in {"quarantined", "failed"} for i in r["items"])
    assert client.get("/api/files?search=branch_a", headers=viewer).json()["total"] >= 1
    assert client.get("/api/files?sort=password_hash", headers=viewer).status_code == 400
    assert client.get("/api/files?page_size=1000", headers=viewer).status_code == 422
    assert client.get("/api/files/nope", headers=viewer).status_code == 404


def test_file_detail_endpoints(client, viewer):
    f = client.get("/api/files?status=completed_with_warnings", headers=viewer).json()["items"][0]
    for sub in ("jobs", "logs", "prediction"):
        assert client.get(f"/api/files/{f['id']}/{sub}", headers=viewer).status_code == 200
    jobs = client.get(f"/api/files/{f['id']}/jobs", headers=viewer).json()
    assert jobs[0]["attempt_number"] == 1 and jobs[0]["task_id"]


def test_retry_rules(client, operator, viewer):
    q = client.get("/api/files?status=quarantined", headers=operator).json()["items"][0]
    assert client.post(f"/api/files/{q['id']}/retry", headers=operator).status_code == 409  # quarantined: not retryable
    assert client.post(f"/api/files/{q['id']}/retry", headers=viewer).status_code == 403


def test_retry_failed_file(client, operator):
    from sqlalchemy import update
    import asyncio
    from app.core.db import SessionLocal
    from app.models import BankFile

    r = client.post("/api/batches", headers=operator, files=[csv_file("retryme")])
    b = wait_done(client, operator, r.json()["id"])
    fid = b["files"][0]["id"]

    async def force_failed():
        async with SessionLocal() as s:
            await s.execute(update(BankFile).where(BankFile.id == fid).values(status="failed", can_retry=True))
            await s.commit()

    # run on the app's loop is unnecessary for sqlite; a fresh loop is fine
    asyncio.run(force_failed())
    rr = client.post(f"/api/files/{fid}/retry", headers=operator)
    assert rr.status_code == 200 and rr.json()["retry_count"] == 1
    end = time.time() + 20
    while time.time() < end:
        f = client.get(f"/api/files/{fid}", headers=operator).json()
        if f["status"] == "completed":
            break
        time.sleep(0.1)
    assert f["status"] == "completed"
    jobs = client.get(f"/api/files/{fid}/jobs", headers=operator).json()
    assert [j["attempt_number"] for j in jobs] == [1, 2]


# ---------------------------------------------------------------- websocket
def test_websocket_rejects_bad_token_with_4401(client):
    from starlette.websockets import WebSocketDisconnect
    with client.websocket_connect("/ws?token=bad") as ws:
        with pytest.raises(WebSocketDisconnect) as exc:
            ws.receive_text()
        assert exc.value.code == 4401


def test_websocket_streams_events(client, operator):
    token = operator["Authorization"].split()[1]
    seen = []
    with client.websocket_connect(f"/ws?token={token}") as ws:
        r = client.post("/api/batches", headers=operator, files=[csv_file("live", rows=4)])
        assert r.status_code == 201
        while True:
            msg = json.loads(ws.receive_text())
            assert set(msg) == {"type", "payload", "timestamp"}
            seen.append(msg["type"])
            if msg["type"] in {"file.completed", "file.failed"}:
                break
    assert seen[0] == "batch.registered"
    assert "file.queued" in seen and "file.processing_started" in seen and "file.progress" in seen
    assert "file.validation_completed" in seen and seen[-1] == "file.completed"


def test_health(client):
    assert client.get("/api/health").json()["status"] == "ok"
