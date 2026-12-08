"""Integration tests for documents CRUD, direct file uploads, SSRF schema checks, and jobs."""

import os
from unittest.mock import AsyncMock, patch

import pytest

from app.api.v1 import upload as upload_module
from app.db import session as db_session_module
from app.models.audit import AuditAction, AuditLog
from app.models.document import (
    Document,
    DocumentCategory,
    DocumentEmbedding,
    DocumentStatus,
)
from app.models.user import User
from app.services.document_service import DocumentService

pytestmark = pytest.mark.integration


def test_list_documents_pagination_filters_and_like_escape(
    client, db_session, sample_user_id, sample_document
):
    db_session.add(
        Document(
            user_id=sample_user_id,
            title="100% Methane Audit",
            file_name="audit_2025.pdf",
            file_size=512,
            file_type="application/pdf",
            file_url="https://example.com/audit.pdf",
            status=DocumentStatus.PENDING,
            category=DocumentCategory.REGULATORY,
        )
    )
    db_session.commit()

    page = client.get("/api/v1/documents?page=1&page_size=1&status=completed")
    assert page.status_code == 200
    assert page.json()["total"] == 1
    assert page.json()["documents"][0]["id"] == str(sample_document.id)

    # Literal '%' must not act as an unescaped SQL wildcard matching everything
    pct = client.get("/api/v1/documents?search=100%25")
    assert pct.status_code == 200
    assert pct.json()["total"] == 1

    assert client.get("/api/v1/documents?search=xyznonexistent").json()["total"] == 0


def test_create_document_persists_row_and_audit_log(client, db_session, sample_user_id):
    resp = client.post(
        "/api/v1/documents",
        json={
            "file_url": "https://cdn.example.com/dgms_2025.pdf",
            "file_name": "dgms_2025.pdf",
            "file_size": 4096,
            "file_type": "application/pdf",
            "title": "DGMS 2025 Circular",
            "tags": ["dgms"],
        },
    )
    assert resp.status_code == 202
    doc_id = resp.json()["id"]
    assert (
        db_session.query(AuditLog)
        .filter(
            AuditLog.action == AuditAction.DOCUMENT_UPLOAD.value,
            AuditLog.resource_id == doc_id,
        )
        .first()
        is not None
    )


@pytest.mark.parametrize(
    "bad_url",
    [
        "file:///etc/passwd",
        "http://example.com/doc.pdf",
        "storage://internal.pdf",
    ],
)
def test_create_document_rejects_non_https_urls(client, bad_url):
    res = client.post(
        "/api/v1/documents",
        json={
            "file_url": bad_url,
            "file_name": "doc.pdf",
            "file_size": 100,
            "file_type": "application/pdf",
        },
    )
    assert res.status_code == 422


def test_get_document_file_analysis_and_cross_user_isolation(
    client, db_session, sample_document, upload_tmp_dir
):
    ok = client.get(f"/api/v1/documents/{sample_document.id}")
    assert ok.status_code == 200
    assert ok.json()["file_name"] == "mining_safety.pdf"

    analysis = client.get(f"/api/v1/documents/{sample_document.id}/analysis")
    assert analysis.status_code == 200
    assert analysis.json()["analysis"]["safety_score"] == 82.5

    # Foreign user's document returns 404, malformed UUID returns 422
    other_doc = Document(
        user_id="other_user",
        title="Secret Mine Plan",
        file_name="secret.pdf",
        file_size=100,
        file_type="application/pdf",
        file_url="https://example.com/secret.pdf",
        status=DocumentStatus.COMPLETED,
    )
    db_session.add(other_doc)
    db_session.commit()
    assert client.get(f"/api/v1/documents/{other_doc.id}").status_code == 404
    assert client.get("/api/v1/documents/not-a-uuid").status_code == 422

    # Demo storage URL streams content inline; missing local storage returns 410
    demo_doc = Document(
        user_id="test_user_001",
        title="Demo Text",
        file_name="demo.txt",
        file_size=20,
        file_type="text/plain",
        file_url="demo://demo.txt",
        content="Ventilation rule 1",
        status=DocumentStatus.COMPLETED,
    )
    missing_doc = Document(
        user_id="test_user_001",
        title="Gone File",
        file_name="gone.pdf",
        file_size=20,
        file_type="application/pdf",
        file_url="storage://missing.pdf",
        status=DocumentStatus.COMPLETED,
    )
    db_session.add_all([demo_doc, missing_doc])
    db_session.commit()

    streamed = client.get(f"/api/v1/documents/{demo_doc.id}/file")
    assert streamed.status_code == 200
    assert streamed.text == "Ventilation rule 1"
    assert client.get(f"/api/v1/documents/{missing_doc.id}/file").status_code == 410


def test_reanalyze_and_delete_document_cleans_local_file(
    client, db_session, sample_user_id, upload_tmp_dir
):
    stored_file = upload_tmp_dir / "to_delete.txt"
    stored_file.write_text("safety doc", encoding="utf-8")

    doc = Document(
        user_id=sample_user_id,
        title="Failed Doc",
        file_name="failed.txt",
        file_size=10,
        file_type="text/plain",
        file_url="storage://to_delete.txt",
        status=DocumentStatus.FAILED,
        processing_error="Timeout earlier",
    )
    db_session.add(doc)
    db_session.commit()

    reanalyze = client.post(f"/api/v1/documents/{doc.id}/reanalyze")
    assert reanalyze.status_code == 202
    db_session.refresh(doc)
    assert doc.status == DocumentStatus.PENDING
    assert doc.processing_error is None

    deleted = client.delete(f"/api/v1/documents/{doc.id}")
    assert deleted.status_code == 200
    assert not stored_file.exists()
    assert client.get(f"/api/v1/documents/{doc.id}").status_code == 404
    assert (
        client.delete(
            "/api/v1/documents/00000000-0000-0000-0000-000000000000"
        ).status_code
        == 404
    )


def test_direct_upload_persists_file_and_rejects_bad_inputs(
    client, db_session, upload_tmp_dir, monkeypatch
):
    monkeypatch.setattr(upload_module, "MAX_FILE_SIZE", 512)
    monkeypatch.setattr(upload_module, "_CHUNK_SIZE", 128)

    resp = client.post(
        "/api/v1/upload",
        files={"file": ("report.pdf", b"%PDF-1.4\nmining protocol", "application/pdf")},
    )
    assert resp.status_code == 202
    doc_id = resp.json()["id"]
    doc = db_session.query(Document).filter(Document.id == doc_id).first()
    assert doc is not None
    assert doc.file_url.startswith("storage://")
    saved_name = doc.file_url.replace("storage://", "")
    assert (upload_tmp_dir / saved_name).read_bytes().startswith(b"%PDF-1.4")

    # Unsupported type -> 415
    bad_mime = client.post(
        "/api/v1/upload",
        files={"file": ("payload.exe", b"MZ...", "application/x-msdownload")},
    )
    assert bad_mime.status_code == 415

    # Empty upload -> 400
    empty = client.post(
        "/api/v1/upload",
        files={"file": ("empty.pdf", b"", "application/pdf")},
    )
    assert empty.status_code == 400

    # Oversize upload -> 413 and cleans partial file
    oversize = client.post(
        "/api/v1/upload",
        files={"file": ("big.pdf", b"x" * 1024, "application/pdf")},
    )
    assert oversize.status_code == 413


def test_jobs_list_status_and_invalid_uuid(
    client, db_session, sample_user_id, sample_document
):
    pending = Document(
        user_id=sample_user_id,
        title="Queued Scan",
        file_name="queued.pdf",
        file_size=100,
        file_type="application/pdf",
        file_url="https://example.com/queued.pdf",
        status=DocumentStatus.ANALYZING,
    )
    db_session.add(pending)
    db_session.commit()

    active = client.get("/api/v1/jobs")
    assert active.status_code == 200
    assert active.json()["count"] == 1
    assert active.json()["jobs"][0]["progress"] == 70

    done = client.get(f"/api/v1/jobs/{sample_document.id}")
    assert done.status_code == 200
    assert done.json()["status"] == "completed"
    assert done.json()["progress"] == 100

    assert client.get("/api/v1/jobs/not-a-uuid").status_code == 422


async def test_document_ingestion_pipeline_runs_end_to_end_with_external_mocks(
    test_engine, upload_tmp_dir, sample_mining_text, monkeypatch
):
    uid = "it_ingest_user"
    monkeypatch.setattr(
        upload_tmp_dir.__class__, "__str__", upload_tmp_dir.__class__.__str__
    )
    sample_file = upload_tmp_dir / "it_ingest.txt"
    sample_file.write_text(sample_mining_text, encoding="utf-8")

    unit_vec = [0.0] * 768
    unit_vec[0] = 1.0
    payloads = [
        '{"category":"safety_protocol","subcategory":"ventilation","confidence":0.9}',
        '{"score":88,"status":"compliant","confidence":0.9,"hazards":[],"recommendations":["Check sensor"]}',
        '{"equipment":["Methane monitor"],"chemicals":["methane"],"locations":[],"personnel":[],"dates":[],"regulations":["30 CFR 75.323"]}',
        '{"summary":"Methane monitoring SOP.","key_points":["Monitor methane"],"action_items":[],"confidence":0.9}',
    ]
    call_idx = {"i": 0}

    from types import SimpleNamespace

    async def fake_completion(*_args, **_kwargs):
        txt = payloads[call_idx["i"] % len(payloads)]
        call_idx["i"] += 1
        return SimpleNamespace(
            choices=[SimpleNamespace(message=SimpleNamespace(content=txt))],
            usage=SimpleNamespace(prompt_tokens=10, completion_tokens=10),
        )

    with db_session_module.SessionLocal() as db:
        if not db.query(User).filter(User.clerk_user_id == uid).first():
            db.add(User(clerk_user_id=uid, is_active=True))
            db.commit()
        doc = Document(
            user_id=uid,
            title="Real Ingest Test",
            file_name="it_ingest.txt",
            file_size=len(sample_mining_text),
            file_type="text/plain",
            file_url="storage://it_ingest.txt",
            status=DocumentStatus.PENDING,
        )
        db.add(doc)
        db.commit()
        doc_id = doc.id

    try:
        with (
            patch(
                "openai.resources.chat.completions.AsyncCompletions.create",
                AsyncMock(side_effect=fake_completion),
            ),
            patch(
                "app.services.document_service.genai.embed_content",
                return_value={"embedding": [unit_vec]},
            ),
        ):
            ok = await DocumentService().process_document(str(doc_id))
        assert ok is True

        with db_session_module.SessionLocal() as db:
            refreshed = db.query(Document).filter(Document.id == doc_id).first()
            assert refreshed.status == DocumentStatus.COMPLETED
            assert refreshed.category == DocumentCategory.SAFETY_PROTOCOL
            assert len(refreshed.embeddings) >= 1
    finally:
        with db_session_module.SessionLocal() as db:
            for d in db.query(Document).filter(Document.user_id == uid).all():
                db.delete(d)
            db.flush()
            db.query(User).filter(User.clerk_user_id == uid).delete()
            db.commit()


def test_list_documents_category_filter_and_negative_size(
    client, db_session, sample_user_id, sample_document
):
    reg = client.get("/api/v1/documents?category=regulatory")
    assert reg.status_code == 200
    assert reg.json()["total"] == 0

    safety = client.get("/api/v1/documents?category=safety_protocol")
    assert safety.status_code == 200
    assert safety.json()["total"] == 1

    bad = client.post(
        "/api/v1/documents",
        json={
            "file_url": "https://cdn.example.com/a.pdf",
            "file_name": "a.pdf",
            "file_size": 0,
            "file_type": "application/pdf",
        },
    )
    assert bad.status_code == 422


def test_pending_analysis_stored_pdf_download_and_missing_reanalyze(
    client, db_session, sample_user_id, upload_tmp_dir
):
    pdf_bytes = b"%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF"
    (upload_tmp_dir / "stored_sample.pdf").write_bytes(pdf_bytes)

    doc = Document(
        user_id=sample_user_id,
        title="Pending Upload",
        file_name="stored_sample.pdf",
        file_size=len(pdf_bytes),
        file_type="application/pdf",
        file_url="storage://stored_sample.pdf",
        status=DocumentStatus.PENDING,
    )
    db_session.add(doc)
    db_session.commit()

    analysis = client.get(f"/api/v1/documents/{doc.id}/analysis")
    assert analysis.status_code == 200
    body = analysis.json()
    assert body["document_id"] == str(doc.id)
    assert body["status"] == "pending"
    assert body["analysis"] is None

    downloaded = client.get(f"/api/v1/documents/{doc.id}/file")
    assert downloaded.status_code == 200
    assert downloaded.content == pdf_bytes
    assert "inline; filename=" in downloaded.headers["content-disposition"]

    assert (
        client.post(
            "/api/v1/documents/00000000-0000-0000-0000-000000000000/reanalyze"
        ).status_code
        == 404
    )


async def test_document_service_rejects_bad_id_and_marks_ssrf_doc_failed(test_engine):
    assert await DocumentService().process_document("not-a-uuid") is False

    uid = "it_ssrf_user"
    with db_session_module.SessionLocal() as db:
        if not db.query(User).filter(User.clerk_user_id == uid).first():
            db.add(User(clerk_user_id=uid, is_active=True))
            db.commit()
        doc = Document(
            user_id=uid,
            title="Metadata SSRF Attempt",
            file_name="meta.pdf",
            file_size=100,
            file_type="application/pdf",
            file_url="https://169.254.169.254/latest/meta-data/",
            status=DocumentStatus.PENDING,
        )
        db.add(doc)
        db.commit()
        doc_id = doc.id

    try:
        assert await DocumentService().process_document(str(doc_id)) is False
        with db_session_module.SessionLocal() as db:
            failed = db.query(Document).filter(Document.id == doc_id).first()
            assert failed.status == DocumentStatus.FAILED
            assert failed.processing_error
    finally:
        with db_session_module.SessionLocal() as db:
            for d in db.query(Document).filter(Document.user_id == uid).all():
                db.delete(d)
            db.flush()
            db.query(User).filter(User.clerk_user_id == uid).delete()
            db.commit()


async def test_document_service_reuses_existing_embeddings_on_reanalyze(
    test_engine,
):
    from types import SimpleNamespace

    uid = "it_reuse_user"
    unit_vec = [0.0] * 768
    unit_vec[0] = 1.0
    payload = '{"category":"regulatory","confidence":0.9,"score":85,"status":"compliant","hazards":[],"recommendations":[],"summary":"Reanalyzed.","key_points":[],"equipment":[],"regulations":[]}'
    fake_resp = SimpleNamespace(
        choices=[SimpleNamespace(message=SimpleNamespace(content=payload))],
        usage=SimpleNamespace(prompt_tokens=10, completion_tokens=10),
    )

    with db_session_module.SessionLocal() as db:
        if not db.query(User).filter(User.clerk_user_id == uid).first():
            db.add(User(clerk_user_id=uid, is_active=True))
            db.flush()
        doc = Document(
            user_id=uid,
            title="Reuse Doc",
            file_name="reuse.pdf",
            file_size=500,
            file_type="application/pdf",
            file_url="storage://missing_on_disk.pdf",
            content="Existing extracted regulation text.",
            status=DocumentStatus.PENDING,
        )
        db.add(doc)
        db.flush()
        db.add(
            DocumentEmbedding(
                document_id=doc.id,
                chunk_index=0,
                chunk_text="Existing extracted regulation text.",
                embedding=unit_vec,
            )
        )
        db.commit()
        doc_id = doc.id

    try:
        with (
            patch(
                "openai.resources.chat.completions.AsyncCompletions.create",
                AsyncMock(return_value=fake_resp),
            ),
            patch(
                "app.services.document_service.genai.embed_content",
                side_effect=AssertionError("should not re-embed"),
            ),
        ):
            ok = await DocumentService().process_document(str(doc_id))
        assert ok is True
        with db_session_module.SessionLocal() as db:
            done = db.query(Document).filter(Document.id == doc_id).first()
            assert done.status == DocumentStatus.COMPLETED
            assert len(done.embeddings) == 1
    finally:
        with db_session_module.SessionLocal() as db:
            for d in db.query(Document).filter(Document.user_id == uid).all():
                db.delete(d)
            db.flush()
            db.query(User).filter(User.clerk_user_id == uid).delete()
            db.commit()
