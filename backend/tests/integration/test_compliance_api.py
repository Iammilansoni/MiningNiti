"""Integration tests for compliance audit API endpoints and end-to-end audit execution."""

import json
import uuid
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from app.db import session as db_session_module
from app.models.audit import AuditLog
from app.models.compliance import AuditStatus, ComplianceAudit, ComplianceMatrixRow
from app.models.document import Document, DocumentEmbedding, DocumentStatus
from app.models.user import User
from app.services import llm_provider
from app.services.compliance_service import ComplianceService

pytestmark = pytest.mark.integration


def test_create_audit_validation_and_list(
    client, db_session, sample_user_id, sample_document
):
    pending_doc = Document(
        user_id=sample_user_id,
        title="Pending SOP",
        file_name="pending.pdf",
        file_size=100,
        file_type="application/pdf",
        file_url="https://example.com/pending.pdf",
        status=DocumentStatus.PENDING,
    )
    db_session.add(pending_doc)
    db_session.commit()

    # Missing regulation doc -> 404
    missing_reg = client.post(
        "/api/v1/compliance/audits",
        json={
            "title": "Bad",
            "regulation_doc_id": "00000000-0000-0000-0000-000000000000",
            "operational_doc_ids": [str(sample_document.id)],
        },
    )
    assert missing_reg.status_code == 404

    # Pending regulation doc -> 400
    pending_reg = client.post(
        "/api/v1/compliance/audits",
        json={
            "title": "Bad",
            "regulation_doc_id": str(pending_doc.id),
            "operational_doc_ids": [str(sample_document.id)],
        },
    )
    assert pending_reg.status_code == 400

    # Pending operational doc -> 400
    pending_op = client.post(
        "/api/v1/compliance/audits",
        json={
            "title": "Bad",
            "regulation_doc_id": str(sample_document.id),
            "operational_doc_ids": [str(pending_doc.id)],
        },
    )
    assert pending_op.status_code == 400

    # Valid audit creation -> 202 and listed
    created = client.post(
        "/api/v1/compliance/audits",
        json={
            "title": "Q4 Safety Audit",
            "regulation_doc_id": str(sample_document.id),
            "operational_doc_ids": [str(sample_document.id)],
        },
    )
    assert created.status_code == 202
    assert created.json()["status"] == "pending"

    listed = client.get("/api/v1/compliance/audits")
    assert listed.status_code == 200
    assert listed.json()["total"] == 1


def test_get_export_delete_and_cross_user_isolation(
    client, db_session, sample_user_id, sample_document
):
    audit = ComplianceAudit(
        user_id=sample_user_id,
        title="Ventilation Matrix",
        regulation_doc_id=sample_document.id,
        operational_doc_ids=[str(sample_document.id)],
        status=AuditStatus.COMPLETED,
        overall_score=100.0,
    )
    db_session.add(audit)
    db_session.flush()
    db_session.add(
        ComplianceMatrixRow(
            audit_id=audit.id,
            clause_index=0,
            clause_text="Monitor methane continuously.",
            section_title="30 CFR 75.323",
            status="compliant",
            assessment="SOP mandates continuous monitors.",
            confidence=0.95,
            evidence_chunks=[],
            recommendations=[],
        )
    )

    foreign_audit = ComplianceAudit(
        user_id="other_user",
        title="Other Operator Audit",
        regulation_doc_id=sample_document.id,
        operational_doc_ids=[],
        status=AuditStatus.COMPLETED,
    )
    db_session.add(foreign_audit)
    db_session.commit()

    detail = client.get(f"/api/v1/compliance/audits/{audit.id}")
    assert detail.status_code == 200
    assert len(detail.json()["rows"]) == 1

    exported = client.get(f"/api/v1/compliance/audits/{audit.id}/export")
    assert exported.status_code == 200
    assert len(exported.json()["matrix"]) == 1

    assert (
        client.get(f"/api/v1/compliance/audits/{foreign_audit.id}").status_code == 404
    )
    assert client.delete(f"/api/v1/compliance/audits/{audit.id}").status_code == 200
    assert client.get(f"/api/v1/compliance/audits/{audit.id}").status_code == 404


async def test_compliance_service_runs_real_pgvector_audit_with_quota_isolation(
    test_engine, monkeypatch
):
    uid = f"comp_user_{uuid.uuid4().hex[:6]}"
    unit_vec = [0.0] * 768
    unit_vec[0] = 1.0

    async def fake_groq(**kwargs):
        user_prompt = kwargs["messages"][-1]["content"]
        if "flameproof" in user_prompt.lower():
            raise RuntimeError("Error code: 429 - rate_limit_exceeded")
        if "signalling" in user_prompt.lower():
            payload = {
                "status": "gap",
                "assessment": "Partial signalling check only.",
                "confidence": 0.72,
                "recommendations": ["Add daily bell test"],
            }
        else:
            payload = {
                "status": "compliant",
                "assessment": "Covered in operational SOP.",
                "confidence": 0.91,
                "recommendations": [],
            }
        return SimpleNamespace(
            choices=[
                SimpleNamespace(message=SimpleNamespace(content=json.dumps(payload)))
            ],
            usage=SimpleNamespace(prompt_tokens=40, completion_tokens=20),
        )

    monkeypatch.setattr(
        llm_provider.groq_client.chat.completions,
        "create",
        AsyncMock(side_effect=fake_groq),
    )
    monkeypatch.setattr(
        llm_provider.get_nvidia_client().chat.completions,
        "create",
        AsyncMock(side_effect=fake_groq),
    )

    with db_session_module.SessionLocal() as db:
        db.add(User(clerk_user_id=uid, is_active=True))
        reg_doc = Document(
            user_id=uid,
            title="CMR 2017",
            file_name="cmr.pdf",
            file_size=4096,
            file_type="application/pdf",
            file_url="https://example.com/cmr.pdf",
            status=DocumentStatus.COMPLETED,
        )
        op_doc = Document(
            user_id=uid,
            title="Mine SOP",
            file_name="sop.pdf",
            file_size=2048,
            file_type="application/pdf",
            file_url="https://example.com/sop.pdf",
            status=DocumentStatus.COMPLETED,
        )
        db.add_all([reg_doc, op_doc])
        db.flush()

        clauses = [
            "Clause 1: Adequate ventilation must be maintained in every district.",
            "Clause 2: Flameproof electrical apparatus shall be inspected weekly.",
            "Clause 3: Every shaft shall have an emergency signalling system.",
            'Definitions: "approved" means approved by the Chief Inspector; '
            '"board" means the Board of Mining; "mine" means any excavation.',
        ]
        for idx, text in enumerate(clauses):
            db.add(
                DocumentEmbedding(
                    document_id=reg_doc.id,
                    chunk_index=idx,
                    chunk_text=text,
                    embedding=unit_vec,
                    section_title=f"Sec {idx + 1}",
                )
            )
        db.add(
            DocumentEmbedding(
                document_id=op_doc.id,
                chunk_index=0,
                chunk_text="Main district ventilation is maintained and inspected every shift.",
                embedding=unit_vec,
                section_title="SOP 1",
            )
        )
        audit = ComplianceAudit(
            user_id=uid,
            title="Real PG Audit",
            regulation_doc_id=reg_doc.id,
            operational_doc_ids=[str(op_doc.id)],
            status=AuditStatus.PENDING,
        )
        db.add(audit)
        db.commit()
        audit_id = audit.id

    try:
        ok = await ComplianceService().run_audit(str(audit_id))
        assert ok is False  # Clause 2 hit 429 quota without aborting other clauses

        with db_session_module.SessionLocal() as db:
            done = (
                db.query(ComplianceAudit).filter(ComplianceAudit.id == audit_id).first()
            )
            assert done.status == AuditStatus.COMPLETED
            assert done.compliant_count == 1
            assert done.gap_count == 1
            assert done.not_applicable_count == 1
            assert (
                done.overall_score == 50.0
            )  # 1 compliant / 2 applicable (excludes error & N/A)
            rows = (
                db.query(ComplianceMatrixRow)
                .filter(ComplianceMatrixRow.audit_id == audit_id)
                .order_by(ComplianceMatrixRow.clause_index)
                .all()
            )
            assert rows[
                0
            ].evidence_chunks  # pgvector/FTS found operational SOP evidence
            assert rows[1].status == "error"
            assert rows[3].status == "not_applicable"
    finally:
        with db_session_module.SessionLocal() as db:
            for a in (
                db.query(ComplianceAudit).filter(ComplianceAudit.user_id == uid).all()
            ):
                db.delete(a)
            for d in db.query(Document).filter(Document.user_id == uid).all():
                db.delete(d)
            db.flush()
            db.query(AuditLog).filter(AuditLog.user_id == uid).delete()
            db.query(User).filter(User.clerk_user_id == uid).delete()
            db.commit()


def test_compliance_missing_and_invalid_audit_id_errors(client):
    assert (
        client.get(
            "/api/v1/compliance/audits/00000000-0000-0000-0000-000000000000"
        ).status_code
        == 404
    )
    assert client.get("/api/v1/compliance/audits/not-a-uuid").status_code == 422
    assert (
        client.get(
            "/api/v1/compliance/audits/00000000-0000-0000-0000-000000000000/export"
        ).status_code
        == 404
    )
    assert (
        client.delete(
            "/api/v1/compliance/audits/00000000-0000-0000-0000-000000000000"
        ).status_code
        == 404
    )


async def test_compliance_service_handles_missing_and_bad_audit_id(test_engine):
    svc = ComplianceService()
    assert await svc.run_audit("not-a-uuid") is False
    assert await svc.run_audit("00000000-0000-0000-0000-000000000000") is False
