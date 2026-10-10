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


def wait_correction_job(client, headers, job_id, timeout=10):
    end = time.time() + timeout
    while time.time() < end:
        response = client.get(f"/api/correction-jobs/{job_id}", headers=headers)
        assert response.status_code == 200, response.text
        job = response.json()
        if job["status"] in {"completed", "failed"}:
            return job
        time.sleep(0.05)
    pytest.fail("correction processing timed out")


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


def test_end_to_end_error_resolution_job(client, operator, viewer, monkeypatch):
    from app.schemas import GeminiDiagnosis
    from app.services import gemini

    source = CSV_HEADER + "FLOW-1,1234567890,22.50,usd,2026-09-01T10:00:00+00:00,credit\n"
    uploaded = client.post("/api/batches", headers=operator,
                           files=[("files", ("flow.csv", source.encode(), "text/csv"))])
    assert uploaded.status_code == 201, uploaded.text
    batch = wait_done(client, operator, uploaded.json()["id"])
    file = batch["files"][0]
    errors = client.get(f"/api/validation/errors?file_id={file['id']}&page_size=100", headers=operator).json()
    error = next(item for item in errors["items"] if item["error_code"] == "INVALID_CURRENCY")

    detail = client.get(f"/api/validation/errors/{error['id']}", headers=operator)
    assert detail.status_code == 200
    assert detail.json()["file_id"] == file["id"] and detail.json()["original_value"] == "usd"
    assert client.get(f"/api/validation/errors/{error['id']}").status_code == 401

    captured_prompt = []

    def fake_generate(prompt):
        captured_prompt.append(prompt)
        return GeminiDiagnosis(
            explanation="The validator expects an ISO currency code.",
            likely_cause="The value used lowercase letters.",
            why_validation_failed="Currency codes must match a supported uppercase code.",
            suggested_correction="INVENTED",
            recommended_resolution_steps=["Review the deterministic suggestion."],
            potential_impact="An invalid code prevents the row from passing validation.",
            confidence=0.9,
            human_review_required=True,
        )

    monkeypatch.setattr(gemini.settings, "gemini_api_key", "test-key")
    monkeypatch.setattr(gemini, "_generate_sync", fake_generate)
    diagnosis = client.post(f"/api/validation/errors/{error['id']}/gemini-analysis", headers=operator)
    assert diagnosis.status_code == 200, diagnosis.text
    assert diagnosis.json()["analysis"]["suggested_correction"] == "USD"
    assert "1234567890" not in captured_prompt[0] and "usd" not in captured_prompt[0]

    monkeypatch.setattr(gemini.settings, "gemini_api_key", None)
    unavailable = client.post(f"/api/validation/errors/{error['id']}/gemini-analysis", headers=operator)
    assert unavailable.status_code == 200 and unavailable.json()["status"] == "unavailable"
    ordinary_upload = client.post(
        "/api/batches", headers=operator,
        files=[csv_file("without-gemini", rows=1)],
    )
    assert wait_done(client, operator, ordinary_upload.json()["id"])["files"][0]["status"] == "completed"

    validation_url = f"/api/validation/errors/{error['id']}/correction/validate"
    submit_url = f"/api/validation/errors/{error['id']}/correction/submit"
    assert client.post(validation_url, headers=viewer, json={"value": "USD"}).status_code == 403
    assert client.post(submit_url, headers=viewer, json={"value": "USD"}).status_code == 403
    assert client.post(validation_url, headers=operator, json={"value": "NOT-A-CURRENCY"}).json()["valid"] is False

    failed_response = client.post(submit_url, headers=operator, json={"value": "NOT-A-CURRENCY"})
    assert failed_response.status_code == 202, failed_response.text
    failed_job = wait_correction_job(client, operator, failed_response.json()["id"])
    assert failed_job["status"] == "failed" and failed_job["validation_result"] == "failed"
    still_open = client.get(f"/api/validation/errors/{error['id']}", headers=operator).json()
    assert still_open["resolution_status"] == "suggested"

    submitted = client.post(submit_url, headers=operator, json={"value": "USD"})
    assert submitted.status_code == 202, submitted.text
    completed_job = wait_correction_job(client, operator, submitted.json()["id"])
    assert completed_job["status"] == "completed"
    assert completed_job["validation_result"] == "passed"
    assert completed_job["anomaly_analysis_result"] == "completed"
    assert completed_job["rejected_record_count"] == 0
    duplicate_submit = client.post(submit_url, headers=operator, json={"value": "USD"})
    assert duplicate_submit.status_code == 202 and duplicate_submit.json()["id"] == submitted.json()["id"]
    resolved = client.get(f"/api/validation/errors/{error['id']}", headers=operator).json()
    assert resolved["resolution_status"] == "resolved"
    transactions = client.get(f"/api/files/{file['id']}/transactions", headers=operator).json()
    assert transactions["items"][0]["validation_status"] == "valid"
    assert transactions["items"][0]["currency"] == "USD"

    audit = client.get(f"/api/audit-logs?entity_type=correction", headers=operator).json()["items"]
    actions = [item["action"] for item in audit if item["entity_id"] == submitted.json()["correction_id"]]
    assert "correction.submitted" in actions and "correction.approved" in actions
    assert actions.count("correction.approved") == 1
    assert not any(item["action"] == "correction.approved" and item["entity_id"] == failed_response.json()["correction_id"]
                   and item["created_at"] < failed_job.get("completed_at", "") for item in audit)
    summary = client.get("/api/dashboard/summary", headers=operator).json()
    assert summary["resolved_errors"] >= 1


def test_future_timestamp_correction_flow(client, operator, monkeypatch):
    from datetime import datetime, timedelta, timezone
    from app.models import ValidationError
    from app.schemas import GeminiDiagnosis
    from app.services import gemini

    now = datetime.now(timezone.utc).replace(microsecond=0)
    invalid_timestamp = (now + timedelta(days=3)).isoformat().replace("+00:00", "Z")
    corrected_timestamp = (now - timedelta(hours=1)).isoformat().replace("+00:00", "Z")
    source = CSV_HEADER + f"TIME-1,1234567890,22.50,USD,{invalid_timestamp},credit\n"
    uploaded = client.post("/api/batches", headers=operator,
                           files=[("files", ("future-time.csv", source.encode(), "text/csv"))])
    assert uploaded.status_code == 201, uploaded.text
    batch = wait_done(client, operator, uploaded.json()["id"])
    file = batch["files"][0]
    errors = client.get(f"/api/validation/errors?file_id={file['id']}&page_size=100", headers=operator).json()
    error = next(item for item in errors["items"] if item["error_code"] == "FUTURE_TIMESTAMP")
    assert error["scope"] == "record" and error["field_name"] == "transaction_timestamp"
    assert error["row_number"] == 1 and error["original_value"] == invalid_timestamp
    error_detail = client.get(f"/api/validation/errors/{error['id']}", headers=operator).json()
    assert error_detail["record_id"]

    captured_prompt = []

    def fake_generate(prompt):
        captured_prompt.append(prompt)
        return GeminiDiagnosis(
            explanation="The timestamp is ahead of the permitted validation window.",
            likely_cause="The source timestamp may be misconfigured.",
            why_validation_failed="The deterministic validator allows no more than 24 hours in the future.",
            suggested_correction=corrected_timestamp,
            recommended_resolution_steps=["Verify the actual time with the source system."],
            potential_impact="The transaction could be assigned to the wrong reporting period.",
            confidence=0.95,
            human_review_required=False,
        )

    monkeypatch.setattr(gemini.settings, "gemini_api_key", "test-key")
    monkeypatch.setattr(gemini, "_generate_sync", fake_generate)
    diagnosis = client.post(f"/api/validation/errors/{error['id']}/gemini-analysis", headers=operator)
    assert diagnosis.status_code == 200 and diagnosis.json()["status"] == "ok"
    assert diagnosis.json()["analysis"]["suggested_correction"] is None
    assert diagnosis.json()["analysis"]["human_review_required"] is True
    assert any("source system" in step for step in diagnosis.json()["analysis"]["recommended_resolution_steps"])
    assert invalid_timestamp in captured_prompt[0] and "transaction_timestamp" in captured_prompt[0]
    assert "Required schema fields: transaction_id, account_number, amount, currency, transaction_timestamp, transaction_type" in captured_prompt[0]
    assert "1234567890" not in captured_prompt[0] and "22.50" not in captured_prompt[0]

    validate_url = f"/api/validation/errors/{error['id']}/correction/validate"
    submit_url = f"/api/validation/errors/{error['id']}/correction/submit"
    rejected_preview = client.post(validate_url, headers=operator, json={"value": invalid_timestamp})
    assert rejected_preview.status_code == 200 and rejected_preview.json()["valid"] is False
    accepted_preview = client.post(validate_url, headers=operator, json={"value": corrected_timestamp})
    assert accepted_preview.status_code == 200 and accepted_preview.json()["valid"] is True

    reason = "Verified against the originating batch timestamp."
    submission = {
        "value": corrected_timestamp, "reason": reason, "file_id": file["id"],
        "record_id": error_detail["record_id"], "field_name": "transaction_timestamp", "timezone": "UTC",
    }
    incomplete = client.post(submit_url, headers=operator, json={"value": corrected_timestamp, "reason": reason})
    assert incomplete.status_code == 422
    wrong_record = {**submission, "record_id": "not-the-transaction-id"}
    assert client.post(submit_url, headers=operator, json=wrong_record).status_code == 409
    wrong_timezone = {**submission, "timezone": "Mars/Noctis"}
    assert client.post(submit_url, headers=operator, json=wrong_timezone).status_code == 422
    submitted = client.post(submit_url, headers=operator,
                            json=submission)
    assert submitted.status_code == 202, submitted.text
    job = wait_correction_job(client, operator, submitted.json()["id"])
    assert job["status"] == "completed" and job["validation_result"] == "passed"
    duplicate = client.post(submit_url, headers=operator, json=submission)
    assert duplicate.status_code == 202 and duplicate.json()["id"] == submitted.json()["id"]
    final_error = client.get(f"/api/validation/errors/{error['id']}", headers=operator).json()
    assert final_error["resolution_status"] == "resolved"
    rows = client.get(f"/api/files/{file['id']}/transactions", headers=operator).json()["items"]
    assert rows[0]["validation_status"] == "valid"
    assert rows[0]["transaction_timestamp"] == corrected_timestamp.replace("Z", "+00:00")
    history = client.get(
        f"/api/audit-logs?entity_type=correction&entity_id={submitted.json()['correction_id']}",
        headers=operator,
    )
    assert history.status_code == 200
    submitted_audit = next(item for item in history.json()["items"] if item["action"] == "correction.submitted")
    assert submitted_audit["details"]["reason"] == reason
    assert submitted_audit["details"]["record_id"] == error_detail["record_id"]
    assert submitted_audit["details"]["timezone"] == "UTC"


@pytest.mark.parametrize(
    ("code", "provider_status", "expected_status", "message_fragment"),
    [
        (401, "UNAUTHENTICATED", "unavailable", "credentials were rejected"),
        (403, "PERMISSION_DENIED", "unavailable", "credentials were rejected"),
        (404, "NOT_FOUND", "unavailable", "unavailable or retired"),
        (429, "RESOURCE_EXHAUSTED", "unavailable", "rate limit"),
        (400, "INVALID_ARGUMENT", "error", "request format"),
        (503, "UNAVAILABLE", "error", "temporarily unavailable"),
    ],
)
def test_gemini_provider_errors_are_classified_without_secrets(
    monkeypatch, code, provider_status, expected_status, message_fragment,
):
    import asyncio
    from app.models import ValidationError
    from app.services import gemini

    class ProviderError(Exception):
        def __init__(self):
            super().__init__("provider failure")
            self.code = code
            self.status = provider_status

    def fail_generation(_prompt):
        raise ProviderError()

    monkeypatch.setattr(gemini.settings, "gemini_api_key", "test-key-not-a-secret")
    monkeypatch.setattr(gemini, "_generate_sync", fail_generation)
    error = ValidationError(
        id="synthetic-provider-error", file_id="synthetic-provider-file", scope="record", row_number=1,
        field_name="currency", original_value="usd", error_code="INVALID_CURRENCY",
        error_message="Currency must be a supported ISO 4217 code.", severity="medium",
        suggested_value="USD", confidence_score=0.98, resolution_status="suggested",
    )

    result = asyncio.run(gemini.generate_gemini_error_analysis(error))

    assert result.status == expected_status
    assert message_fragment in result.message
    assert "test-key-not-a-secret" not in result.message


def test_file_level_schema_error_requires_corrected_file(client, operator, monkeypatch):
    from app.schemas import GeminiDiagnosis
    from app.services import gemini

    schema_csv = "transaction_id,account_number,amount,currency,transaction_timestamp\nSCHEMA-1,1234567890,10,USD,2026-09-01T10:00:00+00:00\n"
    uploaded = client.post("/api/batches", headers=operator,
                           files=[("files", ("schema.csv", schema_csv.encode(), "text/csv"))])
    batch = wait_done(client, operator, uploaded.json()["id"])
    file_id = batch["files"][0]["id"]
    errors = client.get(f"/api/validation/errors?file_id={file_id}", headers=operator).json()
    error = next(item for item in errors["items"] if item["error_code"] == "SCHEMA_MISMATCH")
    assert "transaction_type" in error["expected_columns"]
    assert error["expected_columns"] == ["transaction_id", "account_number", "amount", "currency", "transaction_timestamp", "transaction_type"]
    monkeypatch.setattr(gemini.settings, "gemini_api_key", "test-key")
    monkeypatch.setattr(gemini, "_generate_sync", lambda _prompt: GeminiDiagnosis(
        explanation="The required columns are absent.", likely_cause="An outdated file template was used.",
        why_validation_failed="The deterministic schema validator requires the named columns.",
        suggested_correction="transaction_type", recommended_resolution_steps=["Upload a corrected file."],
        potential_impact="The file cannot be processed.", confidence=0.9, human_review_required=False,
    ))
    diagnosis = client.post(f"/api/validation/errors/{error['id']}/gemini-analysis", headers=operator)
    assert diagnosis.status_code == 200 and diagnosis.json()["status"] == "ok"
    assert diagnosis.json()["analysis"]["suggested_correction"] is None
    assert diagnosis.json()["analysis"]["human_review_required"] is True

    response = client.post(
        f"/api/validation/errors/{error['id']}/correction/submit", headers=operator,
        json={"value": "transaction_type"},
    )
    assert response.status_code == 409
    assert "corrected file" in response.json()["error"]["message"]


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
