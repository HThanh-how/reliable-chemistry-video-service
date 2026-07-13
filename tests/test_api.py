from chemistry_video.domain import JobStatus


def test_health_and_scalar_docs(client):
    live = client.get("/health/live")
    ready = client.get("/health/ready")
    metrics = client.get("/metrics")
    assert live.status_code == 200
    assert ready.json()["status"] == "ready"
    assert ready.headers["Cache-Control"] == "no-store"
    assert metrics.headers["Cache-Control"] == "no-store"
    assert "@scalar/api-reference" in client.get("/docs").text
    assert client.get("/swagger").status_code == 200


def test_w3c_trace_context_is_propagated(client):
    trace_id = "4bf92f3577b34da6a3ce929d0e0e4736"
    response = client.get(
        "/health/live",
        headers={"traceparent": f"00-{trace_id}-00f067aa0ba902b7-01"},
    )
    assert response.headers["X-Trace-ID"] == trace_id
    assert response.headers["X-Request-ID"].startswith("req_")


def test_openapi_documents_auth_errors_and_poll_headers(client):
    schema = client.get("/openapi.json").json()
    assert "APIKeyHeader" in schema["components"]["securitySchemes"]
    operation = schema["paths"]["/api/v1/videos"]["post"]
    assert "409" in schema["paths"]["/api/v1/videos/{job_id}/artifact"]["get"]["responses"]
    artifact_content = schema["paths"]["/api/v1/videos/{job_id}/artifact"]["get"]["responses"][
        "200"
    ]["content"]
    assert set(artifact_content) == {"video/mp4"}
    assert "400" in operation["responses"]
    assert "Location" in operation["responses"]["202"]["headers"]


def test_optional_api_key_is_enforced(client, monkeypatch):
    import chemistry_video.main as module

    monkeypatch.setattr(module.settings, "api_key", "secret")
    assert client.get("/api/v1/videos").status_code == 401
    assert client.get("/api/v1/videos", headers={"X-API-Key": "secret"}).status_code == 200


def test_create_list_get_and_idempotency(client):
    headers = {"Idempotency-Key": "same-request"}
    first = client.post(
        "/api/v1/videos", json={"query": "How does the pH scale work?"}, headers=headers
    )
    second = client.post(
        "/api/v1/videos", json={"query": "How does the pH scale work?"}, headers=headers
    )
    assert first.status_code == 202
    assert first.json()["id"] == second.json()["id"]
    assert first.json()["classification"] == {
        "version": "chemistry-rules-v1",
        "confidence": 1.0,
        "reason": "exact canonical query",
    }
    assert client.get(f"/api/v1/videos/{first.json()['id']}").status_code == 200
    assert client.get("/api/v1/videos").json()["total"] == 1


def test_rejects_idempotency_key_reuse_for_different_request(client):
    headers = {"Idempotency-Key": "reused-key"}
    first = client.post(
        "/api/v1/videos", json={"query": "How does the pH scale work?"}, headers=headers
    )
    conflict = client.post(
        "/api/v1/videos",
        json={"query": "Why do atoms form covalent bonds?"},
        headers=headers,
    )

    assert first.status_code == 202
    assert conflict.status_code == 409
    assert conflict.json()["error"]["code"] == "IDEMPOTENCY_KEY_REUSED"


def test_rejects_out_of_scope_query(client):
    response = client.post("/api/v1/videos", json={"query": "Explain photosynthesis"})
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "UNSUPPORTED_TOPIC"


def test_artifact_state_contract(client, tmp_path):
    response = client.post("/api/v1/videos", json={"query": "Why do atoms form covalent bonds?"})
    job_id = response.json()["id"]
    assert client.get(f"/api/v1/videos/{job_id}/artifact").status_code in (200, 409)


def test_completed_artifact_is_downloadable(client, monkeypatch, tmp_path):
    artifact = tmp_path / "sample.mp4"
    artifact.write_bytes(b"video-content")
    response = client.post(
        "/api/v1/videos",
        json={"query": "What is the difference between ionic and covalent bonding?"},
    )
    job_id = response.json()["id"]
    import chemistry_video.main as module

    module.repository.update(job_id, JobStatus.COMPLETED, 100, artifact_path=str(artifact))
    downloaded = client.get(f"/api/v1/videos/{job_id}/artifact")
    assert downloaded.status_code == 200
    assert downloaded.content == b"video-content"
