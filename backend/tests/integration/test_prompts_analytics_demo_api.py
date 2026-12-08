"""Integration tests for prompts CRUD, analytics aggregations, and demo workspace seeding."""

import uuid

import pytest

from app.models.document import (
    ComplianceStatus,
    Document,
    DocumentCategory,
    DocumentStatus,
)
from app.models.prompt import CustomPrompt

pytestmark = pytest.mark.integration


def test_prompts_crud_lifecycle_and_category_filter(client, db_session):
    created = client.post(
        "/api/v1/prompts",
        json={
            "name": "Methane Inspection Check",
            "prompt": "Summarize all CH4 threshold violations.",
            "description": "Focus on return splits",
            "category": "safety",
        },
    )
    assert created.status_code == 201
    prompt_id = created.json()["id"]

    filtered = client.get("/api/v1/prompts?category=safety")
    assert filtered.status_code == 200
    assert any(p["id"] == prompt_id for p in filtered.json())
    assert client.get("/api/v1/prompts?category=nonexistent").json() == []

    fetched = client.get(f"/api/v1/prompts/{prompt_id}")
    assert fetched.status_code == 200
    assert fetched.json()["name"] == "Methane Inspection Check"

    updated = client.put(
        f"/api/v1/prompts/{prompt_id}",
        json={"name": "Updated Methane Check", "prompt": "List CH4 alerts."},
    )
    assert updated.status_code == 200
    assert updated.json()["name"] == "Updated Methane Check"

    deleted = client.delete(f"/api/v1/prompts/{prompt_id}")
    assert deleted.status_code == 200
    assert client.get(f"/api/v1/prompts/{prompt_id}").status_code == 404


def test_prompts_cross_user_isolation_and_bad_inputs(client, db_session):
    foreign = CustomPrompt(
        user_id="other_user",
        name="Private Prompt",
        prompt_text="Secret query",
        category="compliance",
    )
    db_session.add(foreign)
    db_session.commit()
    db_session.refresh(foreign)

    assert client.get(f"/api/v1/prompts/{foreign.id}").status_code == 404
    assert (
        client.put(f"/api/v1/prompts/{foreign.id}", json={"name": "X"}).status_code
        == 404
    )
    assert client.delete(f"/api/v1/prompts/{foreign.id}").status_code == 404

    assert client.get("/api/v1/prompts/not-a-uuid").status_code == 422
    assert (
        client.post("/api/v1/prompts", json={"name": "", "prompt": "x"}).status_code
        == 422
    )


def test_analytics_dashboard_documents_safety_and_violations(
    client, db_session, sample_user_id, sample_chat_session
):
    db_session.add_all(
        [
            Document(
                user_id=sample_user_id,
                title="Ventilation Standard",
                file_name="vent.pdf",
                file_size=1024,
                file_type="application/pdf",
                file_url="https://example.com/vent.pdf",
                status=DocumentStatus.COMPLETED,
                category=DocumentCategory.REGULATORY,
                safety_score=90.0,
                compliance_status=ComplianceStatus.COMPLIANT,
            ),
            Document(
                user_id=sample_user_id,
                title="Shift Incident Report",
                file_name="incident.pdf",
                file_size=2048,
                file_type="application/pdf",
                file_url="https://example.com/incident.pdf",
                status=DocumentStatus.COMPLETED,
                category=DocumentCategory.INCIDENT_REPORT,
                safety_score=45.0,
                compliance_status=ComplianceStatus.VIOLATION,
                hazards_detected=[
                    {
                        "type": "methane",
                        "severity": "high",
                        "description": "Exceeded 1.2% return split limit",
                        "regulation": "30 CFR 75.323",
                    }
                ],
            ),
        ]
    )
    db_session.commit()

    dash = client.get("/api/v1/analytics/dashboard")
    assert dash.status_code == 200
    d = dash.json()
    assert d["total_documents"] == 2
    assert d["processed_documents"] == 2
    assert d["total_chat_sessions"] == 1
    assert d["compliance_violations"] == 1

    docs = client.get("/api/v1/analytics/documents?days=30")
    assert docs.status_code == 200
    assert len(docs.json()["by_category"]) == 2

    safety = client.get("/api/v1/analytics/safety")
    assert safety.status_code == 200
    assert safety.json()["violation_count"] == 1
    assert safety.json()["compliant_count"] == 1

    violations = client.get("/api/v1/analytics/violations")
    assert violations.status_code == 200
    assert violations.json()["total"] == 1
    assert violations.json()["violations"][0]["regulation"] == "30 CFR 75.323"


def test_demo_seed_populates_once_and_is_idempotent(client, db_session, sample_user_id):
    first = client.post("/api/v1/demo/seed")
    assert first.status_code == 200
    body1 = first.json()
    assert body1["seeded"] is True
    assert body1["documents"] >= 2

    doc_count = (
        db_session.query(Document).filter(Document.user_id == sample_user_id).count()
    )
    assert doc_count == body1["documents"]

    second = client.post("/api/v1/demo/seed")
    assert second.status_code == 200
    body2 = second.json()
    assert body2["seeded"] is False
    assert (
        db_session.query(Document).filter(Document.user_id == sample_user_id).count()
        == doc_count
    )


def test_empty_analytics_dashboard_and_query_bounds(client):
    dash = client.get("/api/v1/analytics/dashboard")
    assert dash.status_code == 200
    body = dash.json()
    assert body["total_documents"] == 0
    assert body["total_chat_sessions"] == 0
    assert body["average_safety_score"] is None

    assert client.get("/api/v1/analytics/documents?days=0").status_code == 422


def test_demo_seed_populates_audits_and_chat_sessions_via_api(client):
    seed = client.post("/api/v1/demo/seed")
    assert seed.status_code == 200
    assert seed.json()["seeded"] is True

    audits = client.get("/api/v1/compliance/audits")
    assert audits.status_code == 200
    assert audits.json()["total"] == 1

    sessions = client.get("/api/v1/chat/sessions")
    assert sessions.status_code == 200
    assert len(sessions.json()) == 1


def test_missing_prompt_update_delete_and_partial_profile_update(client):
    missing_id = str(uuid.uuid4())
    assert (
        client.put(f"/api/v1/prompts/{missing_id}", json={"name": "New"}).status_code
        == 404
    )
    assert client.delete(f"/api/v1/prompts/{missing_id}").status_code == 404

    client.put(
        "/api/v1/user/profile",
        json={"company_name": "SECL Bilaspur", "company_role": "Manager"},
    )
    patched = client.put(
        "/api/v1/user/profile", json={"company_role": "Chief Safety Officer"}
    )
    assert patched.status_code == 200
    assert patched.json()["company_name"] == "SECL Bilaspur"
    assert patched.json()["company_role"] == "Chief Safety Officer"
