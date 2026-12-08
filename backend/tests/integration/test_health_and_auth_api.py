"""Integration tests for health probes, real Clerk RS256 JWT auth, and user profiles."""

import base64
import hashlib
import hmac
import json
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import httpx
import jwt
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa

from app.config import settings
from app.core import security
from app.models.user import User
from app.services import llm_provider

pytestmark = pytest.mark.integration

ISSUER = "https://clerk.miningniti.test"
JWKS_URL = f"{ISSUER}/.well-known/jwks.json"
KID = "miningniti-key-1"


@pytest.fixture
def rsa_keypair():
    return rsa.generate_private_key(public_exponent=65537, key_size=2048)


@pytest.fixture
def clerk_jwks_boundary(monkeypatch, rsa_keypair):
    """Configure real JWKS URL and serve the test public JWK over httpx.MockTransport."""
    monkeypatch.setattr(settings, "CLERK_JWKS_URL", JWKS_URL)
    monkeypatch.setattr(settings, "CLERK_ISSUER", "")
    monkeypatch.setattr(
        settings, "CLERK_AUTHORIZED_PARTIES", ["https://app.miningniti.test"]
    )
    monkeypatch.setattr(security, "_jwks_client", None)

    jwk = json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(rsa_keypair.public_key()))
    jwk["kid"] = KID
    jwk["alg"] = "RS256"

    real_async_client = httpx.AsyncClient
    transport = httpx.MockTransport(
        lambda req: httpx.Response(200, json={"keys": [jwk]})
    )
    with patch(
        "app.core.security.httpx.AsyncClient",
        side_effect=lambda *a, **kw: real_async_client(transport=transport, **kw),
    ):
        yield rsa_keypair

    monkeypatch.setattr(security, "_jwks_client", None)


def _sign_hs256_with_pubkey(private_key, *, kid=KID):
    """Build a raw HS256 token signed with the RSA public PEM to simulate CVE-2024-33663."""

    def b64u(data: bytes) -> str:
        return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")

    now = int(datetime.now(timezone.utc).timestamp())
    header = b64u(json.dumps({"alg": "HS256", "typ": "JWT", "kid": kid}).encode())
    payload = b64u(
        json.dumps(
            {
                "sub": "user_jwt_001",
                "iss": ISSUER,
                "azp": "https://app.miningniti.test",
                "iat": now,
                "exp": now + 300,
            }
        ).encode()
    )
    pub_pem = private_key.public_key().public_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PublicFormat.SubjectPublicKeyInfo,
    )
    sig = b64u(
        hmac.new(pub_pem, f"{header}.{payload}".encode(), hashlib.sha256).digest()
    )
    return f"{header}.{payload}.{sig}"


def _sign_token(private_key, *, alg="RS256", key=None, kid=KID, **claims):
    now = datetime.now(timezone.utc)
    payload = {
        "sub": "user_jwt_001",
        "iss": ISSUER,
        "azp": "https://app.miningniti.test",
        "iat": now,
        "exp": now + timedelta(minutes=5),
    }
    payload.update(claims)
    headers = {"kid": kid} if kid else {}
    return jwt.encode(
        payload, key if key is not None else private_key, algorithm=alg, headers=headers
    )


def test_root_and_liveness_endpoints(client):
    root = client.get("/")
    assert root.status_code == 200
    assert root.json()["docs"] == "/docs"

    live = client.get("/health")
    assert live.status_code == 200
    assert live.json()["status"] == "healthy"


def test_detailed_health_and_provider_checks(client, monkeypatch):
    monkeypatch.setattr(settings, "GROQ_API_KEY", "gsk-test-key")
    monkeypatch.setattr(settings, "NVIDIA_API_KEY", "nvapi-test-key")

    ok_resp = SimpleNamespace(
        choices=[
            SimpleNamespace(finish_reason="stop", message=SimpleNamespace(content="ok"))
        ]
    )
    nv_client = llm_provider.get_nvidia_client()
    monkeypatch.setattr(
        llm_provider.groq_client.chat.completions,
        "create",
        AsyncMock(return_value=ok_resp),
    )
    monkeypatch.setattr(
        nv_client.chat.completions,
        "create",
        AsyncMock(return_value=ok_resp),
    )

    health = client.get("/api/v1/health")
    assert health.status_code == 200
    body = health.json()
    assert body["status"] == "healthy"
    assert body["services"]["database"] == "healthy"

    # Simulate external provider outage -> degraded 200 (never 500)
    monkeypatch.setattr(
        llm_provider.groq_client.chat.completions,
        "create",
        AsyncMock(side_effect=RuntimeError("401 Invalid API key")),
    )
    providers = client.get("/api/v1/health/providers?fresh=true")
    assert providers.status_code == 200
    assert providers.json()["status"] == "degraded"
    assert providers.json()["providers"]["groq"]["ok"] is False


def test_unauthenticated_request_rejected(raw_client):
    res = raw_client.get("/api/v1/documents")
    assert res.status_code in (401, 403)


@pytest.mark.parametrize(
    ("label", "token_factory"),
    [
        (
            "expired",
            lambda k: _sign_token(
                k, exp=datetime.now(timezone.utc) - timedelta(minutes=1)
            ),
        ),
        (
            "wrong_issuer",
            lambda k: _sign_token(k, iss="https://evil.example.com"),
        ),
        (
            "wrong_azp",
            lambda k: _sign_token(k, azp="https://other-frontend.example.com"),
        ),
        (
            "hs256_confusion",
            _sign_hs256_with_pubkey,
        ),
        (
            "unknown_kid",
            lambda k: _sign_token(k, kid="missing-kid"),
        ),
    ],
)
def test_real_jwt_rejects_invalid_tokens(
    raw_client, clerk_jwks_boundary, label, token_factory
):
    token = token_factory(clerk_jwks_boundary)
    res = raw_client.get(
        "/api/v1/user/profile", headers={"Authorization": f"Bearer {token}"}
    )
    assert res.status_code == 401


def test_valid_jwt_provisions_user_and_updates_profile(
    raw_client, db_session, clerk_jwks_boundary
):
    token = _sign_token(clerk_jwks_boundary, sub="fresh_clerk_miner_42")
    headers = {"Authorization": f"Bearer {token}"}

    first = raw_client.get("/api/v1/user/profile", headers=headers)
    assert first.status_code == 200
    assert first.json()["clerk_user_id"] == "fresh_clerk_miner_42"

    db_user = (
        db_session.query(User)
        .filter(User.clerk_user_id == "fresh_clerk_miner_42")
        .first()
    )
    assert db_user is not None and db_user.is_active is True

    updated = raw_client.put(
        "/api/v1/user/profile",
        headers=headers,
        json={
            "full_name": "Ramesh Kumar",
            "company_name": "Bharat Coking Coal",
            "company_role": "Safety Officer",
            "industry_focus": ["underground", "ventilation"],
            "mine_sites": ["Jharia Shaft 4"],
        },
    )
    assert updated.status_code == 200
    data = updated.json()
    assert data["company_name"] == "Bharat Coking Coal"
    assert data["industry_focus"] == ["underground", "ventilation"]
    assert data["mine_sites"] == ["Jharia Shaft 4"]


async def test_startup_recovery_resets_stuck_documents_and_audits(test_engine):
    from app.db import session as db_session_module
    from app.main import _recover_interrupted_work
    from app.models.compliance import AuditStatus, ComplianceAudit
    from app.models.document import Document, DocumentStatus

    uid = "recovery_it_user"
    with db_session_module.SessionLocal() as db:
        if not db.query(User).filter(User.clerk_user_id == uid).first():
            db.add(User(clerk_user_id=uid, is_active=True))
            db.flush()
        doc = Document(
            user_id=uid,
            title="Stuck Doc",
            file_name="stuck.pdf",
            file_size=100,
            file_type="application/pdf",
            file_url="https://example.com/stuck.pdf",
            status=DocumentStatus.PROCESSING,
        )
        reg = Document(
            user_id=uid,
            title="Completed Reg",
            file_name="reg.pdf",
            file_size=100,
            file_type="application/pdf",
            file_url="https://example.com/reg.pdf",
            status=DocumentStatus.COMPLETED,
        )
        db.add_all([doc, reg])
        db.flush()
        audit = ComplianceAudit(
            user_id=uid,
            title="Stuck Audit",
            regulation_doc_id=reg.id,
            operational_doc_ids=[],
            status=AuditStatus.RUNNING,
        )
        db.add(audit)
        db.commit()
        doc_id, audit_id = doc.id, audit.id

    try:
        await _recover_interrupted_work()
        with db_session_module.SessionLocal() as db:
            r_doc = db.query(Document).filter(Document.id == doc_id).first()
            r_audit = (
                db.query(ComplianceAudit).filter(ComplianceAudit.id == audit_id).first()
            )
            assert r_doc.status == DocumentStatus.PENDING
            assert r_doc.processing_error == "Reset after server restart"
            assert r_audit.status == AuditStatus.PENDING
            assert r_audit.processing_error == "Reset after server restart"
    finally:
        with db_session_module.SessionLocal() as db:
            for a in (
                db.query(ComplianceAudit).filter(ComplianceAudit.user_id == uid).all()
            ):
                db.delete(a)
            for d in db.query(Document).filter(Document.user_id == uid).all():
                db.delete(d)
            db.flush()
            db.query(User).filter(User.clerk_user_id == uid).delete()
            db.commit()


def test_detailed_health_returns_503_on_db_error(client, db_session):
    from fastapi.testclient import TestClient

    from app.db.session import get_db
    from app.main import app

    class _DownSession:
        def execute(self, *_a, **_kw):
            raise RuntimeError("database connection lost")

    app.dependency_overrides[get_db] = lambda: _DownSession()
    try:
        res = TestClient(app).get("/api/v1/health")
    finally:
        app.dependency_overrides[get_db] = lambda: db_session
    assert res.status_code == 503
    assert res.json()["status"] == "unhealthy"
