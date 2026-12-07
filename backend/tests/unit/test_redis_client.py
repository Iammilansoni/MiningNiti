"""Unit tests for Redis URL normalization, configuration checks, and /health."""

from unittest.mock import MagicMock, patch

import pytest

from app.core.redis_client import (
    create_redis_client,
    is_local_redis_url,
    is_redis_configured,
    normalize_redis_url,
    summarize_redis_error,
)

pytestmark = pytest.mark.unit


@pytest.mark.parametrize(
    "raw,expected",
    [
        ("", ""),
        ("   ", ""),
        (
            "rediss://fly-123.upstash.io:6379",
            "rediss://fly-123.upstash.io:6379",
        ),
        (
            "rediss://fly-123.upstash.io:6379?tls=true",
            "rediss://fly-123.upstash.io:6379",
        ),
        (
            "redis://fly-123.upstash.io:6379?tls=true",
            "rediss://fly-123.upstash.io:6379",
        ),
        (
            "redis://fly-123.upstash.io:6379?ssl=1&decode=keep",
            "rediss://fly-123.upstash.io:6379?decode=keep",
        ),
        (
            "redis://fly-123.upstash.io:6379",
            "rediss://fly-123.upstash.io:6379",
        ),
    ],
)
def test_normalize_redis_url(raw: str, expected: str):
    assert normalize_redis_url(raw) == expected


def test_is_redis_configured_and_local_detection():
    assert is_local_redis_url("redis://localhost:6379/0") is True
    assert is_local_redis_url("rediss://127.0.0.1:6379") is True
    assert is_local_redis_url("rediss://upstash.io:6379") is False

    assert is_redis_configured("", "production") is False
    assert is_redis_configured("redis://localhost:6379/0", "production") is False
    assert is_redis_configured("redis://localhost:6379/0", "development") is True
    assert is_redis_configured("rediss://upstash.io:6379", "production") is True


def test_create_redis_client_strips_tls_query_without_type_error():
    # redis-py raises TypeError on ping() when `?tls=true` slips into SSLConnection.
    client = create_redis_client("rediss://127.0.0.1:6379?tls=true")
    assert client is not None
    try:
        conn_kwargs = client.connection_pool.connection_kwargs
        assert "tls" not in conn_kwargs
        assert "ssl" not in conn_kwargs
    finally:
        client.close()


@pytest.mark.parametrize(
    "redis_url,env,ping_side_effect,expected_status",
    [
        (
            "redis://localhost:6379/0",
            "production",
            None,
            "not_configured",
        ),
        (
            "rediss://eu1.upstash.io:6379?tls=true",
            "production",
            True,
            "healthy",
        ),
        (
            "redis://localhost:6379/0",
            "development",
            ConnectionError("connection refused"),
            "not_configured",
        ),
        (
            "rediss://eu1.upstash.io:6379",
            "production",
            ConnectionError("auth failed"),
            "unhealthy: ConnectionError",
        ),
    ],
)
def test_health_redis_status(
    client,
    redis_url: str,
    env: str,
    ping_side_effect,
    expected_status: str,
):
    fake_client = MagicMock()
    if isinstance(ping_side_effect, Exception):
        fake_client.ping.side_effect = ping_side_effect
    else:
        fake_client.ping.return_value = True

    with (
        patch("app.core.redis_client.settings.REDIS_URL", redis_url),
        patch("app.core.redis_client.settings.ENVIRONMENT", env),
        patch(
            "app.core.redis_client.create_redis_client",
            return_value=fake_client,
        ),
        patch(
            "app.api.v1.health.check_providers",
            return_value={
                "status": "ok",
                "providers": {
                    "groq": {"ok": True},
                    "nvidia": {"ok": True},
                },
                "checked_at": "2026-01-01T00:00:00Z",
            },
        ),
    ):
        resp = client.get("/api/v1/health")

    assert resp.status_code == 200
    assert resp.json()["services"]["redis"] == expected_status


def test_summarize_redis_error_redacts_secrets_and_classifies_causes():
    err = ConnectionError("Error -2 connecting to secret-db.upstash.io:6379.")
    summary = summarize_redis_error(err)
    assert "secret-db" not in summary
    assert "DNS lookup failed" in summary

    tls_err = ConnectionError("Connection closed by server.")
    assert "TLS/rediss://" in summarize_redis_error(tls_err)
