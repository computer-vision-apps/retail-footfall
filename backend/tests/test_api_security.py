"""Loopback hardening: Host/Origin/Fetch-Metadata checks, body bounds, headers, sanitized errors."""

import json

from conftest import Api


def test_liveness_and_readiness(api: Api) -> None:
    assert api.http.get("/health/live").json() == {"status": "ok"}
    ready = api.http.get("/health/ready").json()
    assert ready["status"] == "ready"
    assert ready["checks"]["database"] == "ok"
    assert ready["checks"]["samples"] == "ok"


# Scenario [SEC-06] (docs/test-scenarios.md)
def test_responses_carry_security_headers_and_are_not_cached(api: Api) -> None:
    response = api.http.get("/api/v1/catalog")
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["referrer-policy"] == "no-referrer"
    assert "frame-ancestors 'none'" in response.headers["content-security-policy"]
    assert "default-src 'self'" in response.headers["content-security-policy"]
    assert response.headers["cache-control"] == "no-store"
    assert "camera=()" in response.headers["permissions-policy"]


def test_a_correlation_id_is_generated_and_a_safe_one_is_echoed(api: Api) -> None:
    generated = api.http.get("/health/live").headers["x-correlation-id"]
    assert len(generated) == 32
    echoed = api.http.get("/health/live", headers={"X-Correlation-ID": "abc-123"}).headers["x-correlation-id"]
    assert echoed == "abc-123"


def test_an_unsafe_correlation_id_is_replaced(api: Api) -> None:
    value = api.http.get("/health/live", headers={"X-Correlation-ID": "bad id\twith spaces"}).headers[
        "x-correlation-id"
    ]
    assert value != "bad id\twith spaces"
    assert len(value) == 32


# Scenario [SEC-02] (docs/test-scenarios.md)
def test_a_foreign_host_header_is_refused(api: Api) -> None:
    response = api.http.get("/health/live", headers={"Host": "evil.example"})
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "host_not_allowed"


# Scenario [SEC-01] (docs/test-scenarios.md)
def test_a_cross_origin_write_is_refused(api: Api) -> None:
    response = api.http.post("/api/v1/sources", json={}, headers={"Origin": "http://evil.example"})
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "origin_not_allowed"


# Scenario [SEC-01] (docs/test-scenarios.md)
def test_a_cross_site_write_without_an_origin_is_refused_by_fetch_metadata(api: Api) -> None:
    response = api.http.post("/api/v1/sources", json={}, headers={"Sec-Fetch-Site": "cross-site"})
    assert response.status_code == 403


def test_the_dev_server_origin_is_allowed(api: Api) -> None:
    response = api.http.post("/api/v1/sources", json={}, headers={"Origin": "http://127.0.0.1:5173"})
    assert response.status_code == 422  # reached validation, so the guard let it through


def test_a_cross_site_read_of_sensitive_data_is_refused(api: Api) -> None:
    response = api.http.get("/api/v1/sources", headers={"Sec-Fetch-Site": "cross-site"})
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "cross_site_blocked"


# Scenario [SEC-03] (docs/test-scenarios.md)
def test_writes_must_be_json(api: Api) -> None:
    response = api.http.post(
        "/api/v1/sources", content="name=x", headers={"Content-Type": "application/x-www-form-urlencoded"}
    )
    assert response.status_code == 415


# Scenario [SEC-03] (docs/test-scenarios.md)
def test_an_oversized_body_is_refused_before_parsing(api: Api) -> None:
    response = api.http.post(
        "/api/v1/sources", content=b"{" + b" " * 70_000 + b"}", headers={"Content-Type": "application/json"}
    )
    assert response.status_code == 413
    assert response.json()["error"]["code"] == "payload_too_large"


# Scenario [SEC-06] (docs/test-scenarios.md)
def test_unknown_routes_return_the_standard_error_shape(api: Api) -> None:
    response = api.http.get("/api/v1/nothing-here")
    assert response.status_code == 404
    error = response.json()["error"]
    assert error["code"] == "not_found"
    assert error["correlationId"] == response.headers["x-correlation-id"]


# Scenario [SEC-06] (docs/test-scenarios.md)
def test_validation_errors_do_not_echo_the_submitted_value(api: Api) -> None:
    submitted = "UNIQUE-SUBMITTED-INPUT"
    response = api.http.post("/api/v1/sources", json={"name": 5, "sampleId": submitted})
    assert response.status_code == 422
    assert submitted not in response.text
    assert response.json()["error"]["code"] == "validation_failed"


def test_the_interactive_docs_that_load_external_scripts_are_not_served(api: Api) -> None:
    assert api.http.get("/docs").status_code == 404
    assert api.http.get("/redoc").status_code == 404


def test_the_openapi_contract_is_published(api: Api) -> None:
    document = api.http.get("/api/v1/openapi.json").json()
    assert "/api/v1/sessions/{session_id}/summary" in document["paths"]
    assert json.dumps(document)  # serialisable
