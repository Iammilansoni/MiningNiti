"""Shared Redis URL normalization and client factory."""

from typing import Optional
from urllib.parse import parse_qs, urlencode, urlparse, urlunparse

import redis

from app.config import settings

_LOCAL_HOSTS = frozenset({"localhost", "127.0.0.1", "::1"})


def normalize_redis_url(raw_url: str) -> str:
    """
    Normalize Redis URLs for redis-py, including Upstash TLS endpoints.

    # WHY: Upstash TLS requires the `rediss://` scheme; appending `?tls=true` passes
    # an unknown `tls='true'` kwarg to `SSLConnection.__init__()` and raises
    # TypeError on connect, while plain `redis://` to `*.upstash.io` fails with
    # ConnectionError (`Connection closed by server`). Strip `tls`/`ssl` flags and
    # upgrade Upstash or `?tls=true` `redis://` URLs to `rediss://`.
    """
    url = raw_url.strip()
    if not url:
        return ""

    parsed = urlparse(url)
    query = parse_qs(parsed.query, keep_blank_values=True)
    use_tls = any(
        val.lower() in {"1", "true", "yes"}
        for key in ("tls", "ssl")
        for val in query.pop(key, [])
    )
    host = (parsed.hostname or "").lower()
    is_upstash = host.endswith(".upstash.io")

    scheme = (
        "rediss"
        if parsed.scheme == "redis" and (use_tls or is_upstash)
        else parsed.scheme
    )
    cleaned_query = urlencode(query, doseq=True)
    return urlunparse(parsed._replace(scheme=scheme, query=cleaned_query))


def summarize_redis_error(exc: Exception) -> str:
    """
    Summarize a Redis failure cleanly for /health without leaking hostnames,
    ports, or credentials contained in raw exception strings.
    """
    kind = type(exc).__name__
    msg = str(exc).lower()
    if "closed by server" in msg or "eof" in msg:
        return f"{kind} (connection closed; TLS/rediss:// required)"
    if any(
        tok in msg
        for tok in (
            "name or service not known",
            "nodename nor servname",
            "getaddrinfo",
            "name resolution",
            "error -2",
            "error -3",
            "error -5",
        )
    ):
        return f"{kind} (DNS lookup failed; check endpoint)"
    if any(tok in msg for tok in ("certificate", "ssl", "tls")):
        return f"{kind} (TLS handshake failed)"
    if "refused" in msg:
        return f"{kind} (connection refused)"
    return kind


def is_local_redis_url(raw_url: Optional[str] = None) -> bool:
    """Return True when the configured Redis URL points at loopback."""
    url = (settings.REDIS_URL if raw_url is None else raw_url).strip()
    if not url:
        return False
    return (urlparse(url).hostname or "").lower() in _LOCAL_HOSTS


def is_redis_configured(
    raw_url: Optional[str] = None,
    environment: Optional[str] = None,
) -> bool:
    """
    Return False when Redis is unset or production still uses default localhost.
    """
    url = (settings.REDIS_URL if raw_url is None else raw_url).strip()
    if not url:
        return False

    env = (settings.ENVIRONMENT if environment is None else environment).lower()
    return not (env == "production" and is_local_redis_url(url))


def create_redis_client(
    raw_url: Optional[str] = None,
    *,
    decode_responses: bool = True,
    socket_timeout: Optional[float] = 1.0,
) -> Optional[redis.Redis]:
    """Create a configured Redis client, returning None when URL is blank."""
    url = normalize_redis_url(settings.REDIS_URL if raw_url is None else raw_url)
    if not url:
        return None
    return redis.Redis.from_url(
        url,
        decode_responses=decode_responses,
        socket_timeout=socket_timeout,
    )
