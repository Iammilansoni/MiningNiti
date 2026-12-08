"""Integration test fixtures backed by real PostgreSQL (pgvector + full-text)."""

from __future__ import annotations

import os
from typing import Generator
from urllib.parse import urlsplit, urlunsplit

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

from app.api.deps import get_current_user_id
from app.api.v1 import upload as upload_module
from app.config import settings
from app.db import session as db_session_module
from app.db.session import get_db
from app.main import app
from app.models.base import Base
from app.models.chat import ChatSession
from app.models.document import (
    Document,
    DocumentCategory,
    DocumentEmbedding,
    DocumentStatus,
)
from app.models.user import User

DEFAULT_TEST_DB_URL = (
    "postgresql+psycopg2://postgres:postgres@localhost:5432/miningniti_test"
)
_CONNECT_KWARGS = {"pool_pre_ping": True, "connect_args": {"connect_timeout": 5}}


def _resolve_url() -> str:
    explicit = os.environ.get("TEST_DATABASE_URL")
    if explicit:
        return explicit
    configured = os.environ.get("DATABASE_URL", "")
    if configured.startswith("postgresql"):
        return configured
    return DEFAULT_TEST_DB_URL


def _with_database(url: str, database: str) -> str:
    parts = urlsplit(url)
    return urlunsplit(
        (parts.scheme, parts.netloc, f"/{database}", parts.query, parts.fragment)
    )


def _ensure_database_exists(url: str) -> None:
    target = urlsplit(url).path.lstrip("/")
    if not target:
        return
    admin = create_engine(
        _with_database(url, "postgres"), isolation_level="AUTOCOMMIT", **_CONNECT_KWARGS
    )
    try:
        with admin.connect() as conn:
            exists = conn.execute(
                text("SELECT 1 FROM pg_database WHERE datname = :name"),
                {"name": target},
            ).scalar()
            if not exists:
                conn.execute(text(f'CREATE DATABASE "{target}"'))
    finally:
        admin.dispose()


def _ensure_schema_extensions_and_columns(engine: Engine) -> None:
    """Create pgvector/pg_trgm extensions, tables, full-text generated column, and migration columns."""
    with engine.connect() as conn:
        conn.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
        conn.execute(text("CREATE EXTENSION IF NOT EXISTS pg_trgm"))
        conn.commit()

    Base.metadata.create_all(bind=engine, checkfirst=True)

    with engine.connect() as conn:
        conn.execute(text("""
                ALTER TABLE document_embeddings
                ADD COLUMN IF NOT EXISTS chunk_tsv tsvector
                GENERATED ALWAYS AS (to_tsvector('english', chunk_text)) STORED
                """))
        conn.execute(text("""
                CREATE INDEX IF NOT EXISTS idx_embeddings_chunk_tsv
                ON document_embeddings USING gin (chunk_tsv)
                """))
        conn.execute(text("""
                ALTER TABLE compliance_audits
                ADD COLUMN IF NOT EXISTS not_applicable_count INTEGER
                """))
        conn.commit()


@pytest.fixture(scope="session")
def test_engine() -> Generator[Engine, None, None]:
    url = _resolve_url()
    try:
        _ensure_database_exists(url)
        engine = create_engine(url, **_CONNECT_KWARGS)
        _ensure_schema_extensions_and_columns(engine)
    except Exception as exc:  # pragma: no cover
        pytest.skip(f"PostgreSQL unavailable ({url}): {exc}")

    # Point module-level engine/SessionLocal at the test DB for background/health checks.
    orig_engine = db_session_module.engine
    orig_session_local = db_session_module.SessionLocal
    db_session_module.engine = engine
    db_session_module.SessionLocal = sessionmaker(
        autocommit=False, autoflush=False, bind=engine
    )
    try:
        yield engine
    finally:
        db_session_module.engine = orig_engine
        db_session_module.SessionLocal = orig_session_local
        engine.dispose()


@pytest.fixture(scope="function")
def db_session(test_engine: Engine) -> Generator[Session, None, None]:
    """Per-test DB session wrapped in a transaction + SAVEPOINT, rolled back on teardown."""
    connection = test_engine.connect()
    transaction = connection.begin()

    TestingSession = sessionmaker(
        bind=connection,
        autocommit=False,
        autoflush=False,
        join_transaction_mode="create_savepoint",
    )
    session = TestingSession()
    session.add(User(clerk_user_id="test_user_001", is_active=True))
    session.add(User(clerk_user_id="other_user", is_active=True))
    session.commit()

    try:
        yield session
    finally:
        session.close()
        if transaction.is_active:
            transaction.rollback()
        connection.close()


@pytest.fixture(scope="function")
def upload_tmp_dir(tmp_path, monkeypatch):
    monkeypatch.setattr(upload_module, "UPLOAD_DIR", str(tmp_path))
    monkeypatch.setattr(settings, "UPLOAD_DIR", str(tmp_path))
    monkeypatch.setattr("app.core.url_guard.settings.UPLOAD_DIR", str(tmp_path))
    return tmp_path


@pytest.fixture(scope="function")
def client(db_session: Session, upload_tmp_dir) -> Generator[TestClient, None, None]:
    """Authenticated FastAPI TestClient using the isolated per-test Postgres session."""
    app.dependency_overrides[get_db] = lambda: db_session
    app.dependency_overrides[get_current_user_id] = lambda: "test_user_001"
    try:
        yield TestClient(app)
    finally:
        app.dependency_overrides.clear()


@pytest.fixture(scope="function")
def raw_client(
    db_session: Session, upload_tmp_dir
) -> Generator[TestClient, None, None]:
    """FastAPI TestClient with real JWT auth enabled (only DB overridden to savepoint session)."""
    app.dependency_overrides[get_db] = lambda: db_session
    try:
        yield TestClient(app)
    finally:
        app.dependency_overrides.clear()


@pytest.fixture
def sample_user_id() -> str:
    return "test_user_001"


@pytest.fixture
def sample_document(db_session: Session, sample_user_id: str) -> Document:
    doc = Document(
        user_id=sample_user_id,
        title="Test Mining Safety Protocol",
        file_name="mining_safety.pdf",
        file_size=102400,
        file_type="application/pdf",
        file_url="https://example.com/mining_safety.pdf",
        status=DocumentStatus.COMPLETED,
        category=DocumentCategory.SAFETY_PROTOCOL,
        content="Underground coal mine safety procedures and methane monitoring.",
        total_pages=25,
        summary="A guide to mining safety.",
        key_points=["Wear PPE", "Check ventilation"],
        safety_score=82.5,
        classification_confidence=0.95,
    )
    db_session.add(doc)
    db_session.commit()
    db_session.refresh(doc)
    return doc


@pytest.fixture
def sample_embedding(
    db_session: Session, sample_document: Document
) -> DocumentEmbedding:
    vec = [0.0] * 768
    vec[0] = 1.0
    emb = DocumentEmbedding(
        document_id=sample_document.id,
        chunk_index=0,
        chunk_text="Underground coal mines require methane monitoring below 1.0 percent per 30 CFR 75.323.",
        embedding=vec,
        page_numbers=[12, 13],
        section_title="Ventilation Requirements",
        start_page=12,
    )
    db_session.add(emb)
    db_session.commit()
    db_session.refresh(emb)
    return emb


@pytest.fixture
def sample_chat_session(db_session: Session, sample_user_id: str) -> ChatSession:
    session = ChatSession(
        user_id=sample_user_id,
        title="Test Chat Session",
        document_context=[],
    )
    db_session.add(session)
    db_session.commit()
    db_session.refresh(session)
    return session
