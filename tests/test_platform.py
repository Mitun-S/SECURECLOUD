"""Health, SPA serving, security headers, telemetry and configuration behaviour."""

import importlib

from backend.app import config


def test_health_reports_components(client):
    res = client.get("/health")
    assert res.status_code == 200
    body = res.json()
    assert body["status"] == "ok"
    assert body["database"] == "AVAILABLE"
    assert body["ml"] == "AVAILABLE"
    expected = {"local": "LOCAL FALLBACK", "database": "DATABASE AVAILABLE", "s3": "S3 AVAILABLE"}[config.STORAGE_BACKEND]
    assert body["storage"] == expected
    assert body["storage_details"]["is_persistent_cloud"] is (config.STORAGE_BACKEND != "local")
    assert body["version"] == config.APP_VERSION
    # ClamAV is optional: absence is reported honestly but does not make the app unhealthy
    assert body["health"] == "HEALTHY"
    assert "secret" not in res.text.lower()


def test_health_reports_deployed_commit(client, monkeypatch):
    """CI waits for /health to report the pushed SHA before smoke-testing production."""
    assert client.get("/health").json()["commit"] == "unknown"
    monkeypatch.setenv("RENDER_GIT_COMMIT", "0123456789abcdef0123456789abcdef01234567")
    assert client.get("/health").json()["commit"] == "0123456789abcdef0123456789abcdef01234567"
    monkeypatch.setenv("VERCEL_GIT_COMMIT_SHA", "89abcdef0123456789abcdef0123456789abcdef")
    assert client.get("/health").json()["commit"] == "89abcdef0123456789abcdef0123456789abcdef"


def test_health_aliases(client):
    assert client.get("/api/health").status_code == 200
    assert client.get("/healthz").json() == {"status": "ok"}


def test_security_headers(client):
    res = client.get("/health")
    assert res.headers["x-content-type-options"] == "nosniff"
    assert res.headers["x-frame-options"] == "SAMEORIGIN"
    assert "x-request-id" in res.headers
    assert "permissions-policy" in res.headers


def test_unknown_api_route_is_json_404(client):
    res = client.get("/api/does-not-exist")
    assert res.status_code == 404
    assert res.json()["detail"] == "Not found"


def test_spa_fallback_does_not_traverse(client):
    res = client.get("/..%2f..%2fbackend%2fapp%2fconfig.py")
    assert "JWT_SECRET" not in res.text


def test_openapi_available(client):
    assert client.get("/openapi.json").status_code == 200


def test_metrics_open_without_token(client):
    res = client.get("/metrics")
    assert res.status_code == 200
    assert "securecloud" in res.text


def test_metrics_token_enforced(client, monkeypatch):
    from backend.app.api import telemetry
    monkeypatch.setattr(telemetry, "METRICS_TOKEN", "prom-token")
    assert client.get("/metrics").status_code == 401
    assert client.get("/metrics", headers={"Authorization": "Bearer prom-token"}).status_code == 200


def test_live_telemetry_is_admin_only(client, user_headers, admin_headers):
    assert client.get("/api/telemetry/live").status_code == 401
    assert client.get("/api/telemetry/live", headers=user_headers).status_code == 403
    assert client.get("/api/telemetry/live", headers=admin_headers).status_code == 200


def test_auth_config_endpoint(client):
    body = client.get("/api/auth/config").json()
    assert body["admin_self_registration"] is True
    assert body["admin_registration_code_required"] is False
    assert body["max_upload_bytes"] == config.MAX_UPLOAD_SIZE_BYTES


def test_blank_env_values_fall_back_to_defaults(monkeypatch):
    """Hosting dashboards often create blank variables; they must not blank out passwords."""
    monkeypatch.setenv("DEMO_ADMIN_PASSWORD", "   ")
    monkeypatch.setenv("MAX_UPLOAD_SIZE_MB", "")
    assert config._env_str("DEMO_ADMIN_PASSWORD", "fallback") == "fallback"
    assert config._env_int("MAX_UPLOAD_SIZE_MB", 7) == 7


def test_platform_detection(monkeypatch):
    monkeypatch.setenv("RENDER", "true")
    monkeypatch.setenv("ENVIRONMENT", "")
    monkeypatch.setenv("RENDER_EXTERNAL_URL", "https://securecloud.onrender.com")
    reloaded = importlib.reload(config)
    try:
        assert reloaded.HOSTING_PLATFORM == "render"
        assert reloaded.IS_PRODUCTION is True
        assert reloaded.PUBLIC_BASE_URL == "https://securecloud.onrender.com"
    finally:
        monkeypatch.delenv("RENDER")
        monkeypatch.setenv("ENVIRONMENT", "test")
        importlib.reload(config)


def test_vercel_detection_and_upload_limit(monkeypatch):
    """Vercel refuses bodies over 4.5 MB, so the app's own limit must stay below that there."""
    monkeypatch.setenv("VERCEL", "1")
    monkeypatch.setenv("ENVIRONMENT", "")
    monkeypatch.setenv("MAX_UPLOAD_SIZE_MB", "50")
    monkeypatch.setenv("VERCEL_PROJECT_PRODUCTION_URL", "securecloud.vercel.app")
    reloaded = importlib.reload(config)
    try:
        assert reloaded.HOSTING_PLATFORM == "vercel"
        assert reloaded.IS_PRODUCTION is True
        assert reloaded.PUBLIC_BASE_URL == "https://securecloud.vercel.app"
        assert reloaded.MAX_UPLOAD_SIZE_BYTES == 4 * 1024 * 1024
        monkeypatch.setenv("MAX_UPLOAD_SIZE_MB", "2")  # a lower limit is kept
        assert importlib.reload(config).MAX_UPLOAD_SIZE_BYTES == 2 * 1024 * 1024
    finally:
        for name in ("VERCEL", "VERCEL_PROJECT_PRODUCTION_URL", "MAX_UPLOAD_SIZE_MB"):
            monkeypatch.delenv(name)
        monkeypatch.setenv("ENVIRONMENT", "test")
        importlib.reload(config)


def test_postgres_tables_have_row_level_security(db):
    """On Postgres (CI job / production), every app table has RLS enabled."""
    from sqlalchemy import text
    from backend.app.database import IS_SQLITE, Base
    if IS_SQLITE:
        import pytest
        pytest.skip("Row level security is a Postgres feature")
    rows = db.execute(text("SELECT relname, relrowsecurity FROM pg_class WHERE relkind = 'r' AND relnamespace = 'public'::regnamespace")).all()
    status = {name: rls for name, rls in rows}
    missing = [t.name for t in Base.metadata.sorted_tables if not status.get(t.name)]
    assert missing == []
