"""Unit tests for idempotent guest demo workspace seeding and demo:// streaming."""

from unittest.mock import AsyncMock, patch

import pytest

from app.models.chat import ChatMessage, ChatSession
from app.models.compliance import AuditStatus, ComplianceAudit, ComplianceMatrixRow
from app.models.document import Document, DocumentEmbedding, DocumentStatus

pytestmark = pytest.mark.unit


def test_seed_demo_populates_empty_workspace_and_is_idempotent(client, db_session):
    with patch(
        "app.services.demo_seed.DocumentService._embed_batch",
        new=AsyncMock(return_value=[None] * 6),
    ):
        first = client.post("/api/v1/demo/seed")
        assert first.status_code == 200
        body1 = first.json()
        assert body1["seeded"] is True
        assert body1["documents"] == 3
        assert body1["audits"] == 1
        assert body1["sessions"] == 1

        docs = (
            db_session.query(Document).filter(Document.user_id == "test_user_001").all()
        )
        assert len(docs) == 3
        assert all(doc.status == DocumentStatus.COMPLETED for doc in docs)

        chunks = (
            db_session.query(DocumentEmbedding)
            .filter(DocumentEmbedding.document_id.in_([d.id for d in docs]))
            .all()
        )
        assert len(chunks) == 6
        assert all(len(c.embedding) == 768 for c in chunks)

        audits = (
            db_session.query(ComplianceAudit)
            .filter(ComplianceAudit.user_id == "test_user_001")
            .all()
        )
        assert len(audits) == 1
        assert audits[0].status == AuditStatus.COMPLETED
        rows = (
            db_session.query(ComplianceMatrixRow)
            .filter(ComplianceMatrixRow.audit_id == audits[0].id)
            .all()
        )
        assert len(rows) == 4

        sessions = (
            db_session.query(ChatSession)
            .filter(ChatSession.user_id == "test_user_001")
            .all()
        )
        assert len(sessions) == 1
        msgs = (
            db_session.query(ChatMessage)
            .filter(ChatMessage.session_id == sessions[0].id)
            .all()
        )
        assert len(msgs) == 2

        # Second call does not duplicate records.
        second = client.post("/api/v1/demo/seed")
        assert second.status_code == 200
        assert second.json()["seeded"] is False
        assert second.json()["documents"] == 3
        assert (
            db_session.query(Document)
            .filter(Document.user_id == "test_user_001")
            .count()
            == 3
        )


def test_seed_demo_does_not_add_files_to_nonempty_workspace(
    client, db_session, sample_document
):
    res = client.post("/api/v1/demo/seed")
    assert res.status_code == 200
    assert res.json()["seeded"] is False
    assert res.json()["reason"] == "workspace_not_empty"
    assert (
        db_session.query(Document).filter(Document.user_id == "test_user_001").count()
        == 1
    )


def test_demo_scheme_document_streams_text_content(client, db_session):
    with patch(
        "app.services.demo_seed.DocumentService._embed_batch",
        new=AsyncMock(return_value=[None] * 6),
    ):
        seed_res = client.post("/api/v1/demo/seed")
        assert seed_res.status_code == 200

    doc = db_session.query(Document).filter(Document.user_id == "test_user_001").first()
    assert doc is not None

    file_res = client.get(f"/api/v1/documents/{doc.id}/file")
    assert file_res.status_code == 200
    assert "text/plain" in file_res.headers["content-type"]
    assert doc.content is not None
    assert file_res.text == doc.content
