"""Shared Redis URL normalization and client factory."""

from typing import Optional
from urllib.parse import parse_qs, urlencode, urlparse, urlunparse

import redis

from app.config import settings

_LOCAL_HOSTS = frozenset({"localhost", "127.0.0.1", "::1"})


def normalize_redis_url(raw_url: str) -> str:
    """
    Normalize Redis URLs for redis-py, including Upstash TLS endpoints.

    # WHY: Upstash TLS uses the `rediss://` scheme; appending `?tls=true` passes
    # an unknown `tls='true'` kwarg to `SSLConnection.__init__()` and raises
    # TypeError on connect. Strip `tls`/`ssl` query flags cleanly and upgrade
    # `redis://...?tls=true` to `rediss://`.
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

    scheme = "rediss" if use_tls and parsed.scheme == "redis" else parsed.scheme
    cleaned_query = urlencode(query, doseq=True)
    return urlunparse(parsed._replace(scheme=scheme, query=cleaned_query))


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
