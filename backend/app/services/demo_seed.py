"""Idempotent starter workspace seeding for 1-click guest demos."""

import hashlib
import logging
import math
from datetime import datetime, timezone
from typing import Any, Dict, List

from sqlalchemy.orm import Session

from app.models.chat import ChatMessage, ChatSession
from app.models.compliance import AuditStatus, ComplianceAudit, ComplianceMatrixRow
from app.models.document import (
    ComplianceStatus,
    Document,
    DocumentCategory,
    DocumentEmbedding,
    DocumentStatus,
)
from app.services.document_service import DocumentService

logger = logging.getLogger(__name__)

_EMBED_DIM = 768

_SAMPLE_DOCS: List[Dict[str, Any]] = [
    {
        "slug": "msha_part75_sample.txt",
        "title": "MSHA 30 CFR Part 75 Underground Ventilation & Combustible Dust Standards",
        "file_url": "demo://msha_part75_sample.txt",
        "category": DocumentCategory.REGULATORY,
        "subcategory": "Underground Coal Safety Regulations",
        "classification_confidence": 0.98,
        "safety_score": 94.0,
        "compliance_status": ComplianceStatus.COMPLIANT,
        "summary": (
            "Federal underground coal mine standards governing methane monitoring triggers "
            "(1.0% adjustment, 1.5% withdrawal under 30 CFR 75.323), float coal dust cleanup "
            "(30 CFR 75.400), and self-contained self-rescuer (SCSR) emergency caches."
        ),
        "key_points": [
            "30 CFR 75.323 requires ventilation adjustments when methane reaches 1.0 percent and worker withdrawal at 1.5 percent.",
            "30 CFR 75.400 prohibits loose coal and float coal dust accumulation in active workings and on diesel equipment.",
            "SCSR oxygen devices must provide at least one hour of breathable oxygen along designated escapeways.",
        ],
        "hazards_detected": [],
        "safety_recommendations": [
            "Verify handheld and machine-mounted methane monitors before each production shift.",
        ],
        "entities": {
            "equipment": ["SCSR Oxygen Device", "Continuous Methane Monitor"],
            "chemicals": ["methane", "float coal dust"],
            "locations": ["Return Air Split", "Designated Escapeway"],
            "personnel": ["Certified Mine Examiner", "Ventilation Engineer"],
            "dates": ["Quarterly Drill Cycle"],
            "regulations": ["30 CFR 75.323", "30 CFR 75.400"],
        },
        "tags": ["demo", "regulatory", "msha", "ventilation"],
        "chunks": [
            (
                "30 CFR 75.323 — Methane Concentration Action Levels",
                "Methane monitoring is mandatory under 30 CFR 75.323. When methane reaches "
                "1.0 percent in a return air split or active working place, immediate ventilation "
                "changes or adjustments must reduce concentration below 1.0 percent. At 1.5 percent "
                "methane, electric power shall be de-energized and all persons except authorized "
                "remediation personnel shall withdraw from the affected area.",
            ),
            (
                "30 CFR 75.400 — Combustible Coal Dust & SCSR Escapeways",
                "Under 30 CFR 75.400, loose coal, float coal dust deposited on rock-dusted "
                "surfaces, and oily rags shall be cleaned up and never allowed to accumulate in "
                "active workings or on diesel-powered haulage equipment. Each underground miner "
                "must have a 1-hour SCSR within 30 minutes travel along designated escapeways.",
            ),
        ],
    },
    {
        "slug": "shaft_c_ventilation_audit.txt",
        "title": "DGMS Shaft C Ventilation & Methane Monitoring Audit (Q3)",
        "file_url": "demo://shaft_c_ventilation_audit.txt",
        "category": DocumentCategory.SAFETY_PROTOCOL,
        "subcategory": "Shaft Ventilation Inspection",
        "classification_confidence": 0.95,
        "safety_score": 74.0,
        "compliance_status": ComplianceStatus.WARNING,
        "summary": (
            "Q3 ventilation audit of underground Shaft C documents intermittent return-air "
            "methane spikes at 1.2% near Panel 4B and a 14-hour overdue anemometer calibration log."
        ),
        "key_points": [
            "Return-air methane spiked to 1.2 percent in Panel 4B due to temporary brattice cloth tears.",
            "Booster fan lockout verification log is complete, but the manual anemometer calibration log is 14 hours overdue.",
            "Refuge chamber SCSR cache inventory passed all 1-hour seal integrity checks.",
        ],
        "hazards_detected": [
            {
                "type": "Methane Accumulation",
                "severity": "high",
                "description": "1.2% return-air methane reading recorded in Panel 4B (> 1.0% threshold under 30 CFR 75.323).",
            },
            {
                "type": "Overdue Ventilation Log",
                "severity": "medium",
                "description": "Shaft C manual airflow anemometer calibration log exceeded the 24-hour shift window by 14 hours.",
            },
        ],
        "safety_recommendations": [
            "Repair Panel 4B line brattice and re-verify return split methane below 1.0% prior to resuming cutting.",
            "Complete digital counter-signature for Shaft C shift ventilation log.",
        ],
        "entities": {
            "equipment": ["Auxiliary Booster Fan", "Digital Anemometer"],
            "chemicals": ["methane"],
            "locations": ["Shaft C", "Panel 4B Return Split"],
            "personnel": ["Shift Overman", "Ventilation Officer"],
            "dates": ["Q3 Inspection Cycle"],
            "regulations": ["DGMS CMR 2017 Reg. 153", "30 CFR 75.323"],
        },
        "tags": ["demo", "ventilation", "dgms", "shaft-c"],
        "chunks": [
            (
                "Panel 4B Return Split Readings",
                "During Q3 pre-shift inspection in Shaft C Panel 4B, portable methanometer readings "
                "reached 1.2 percent methane after temporary brattice damage diverted intake air. "
                "Ventilation crew adjusted auxiliary fan louvers and restored airflow within 40 minutes.",
            ),
            (
                "Ventilation Log & SCSR Readiness",
                "Booster fan electrical interlocks and SCSR oxygen caches passed monthly inspection. "
                "However, the Shaft C anemometer calibration log was signed 14 hours late, triggering "
                "a DGMS CMR 2017 Reg. 153 warning for supervisory counter-signature.",
            ),
        ],
    },
    {
        "slug": "pit2_haulage_inspection.txt",
        "title": "Conveyor Transfer B & Haulage Pre-Shift Inspection — Pit 2",
        "file_url": "demo://pit2_haulage_inspection.txt",
        "category": DocumentCategory.INCIDENT_REPORT,
        "subcategory": "Equipment & Dust Hazard Inspection",
        "classification_confidence": 0.92,
        "safety_score": 58.0,
        "compliance_status": ComplianceStatus.VIOLATION,
        "summary": (
            "Pre-shift equipment and dust audit in Pit 2 flagged uncleaned float coal dust "
            "around Conveyor Transfer B and minor hydraulic seal seepage on Caterpillar D11 dozer #4."
        ),
        "key_points": [
            "Float coal dust exceeded 2 mm thickness across 18 meters of Conveyor Transfer B rollers.",
            "Caterpillar D11 track-type tractor #4 showed hydraulic cylinder seal seepage before 500-hour PM.",
            "Immediate stone-dusting and washdown ordered before conveyor restart.",
        ],
        "hazards_detected": [
            {
                "type": "Combustible Coal Dust",
                "severity": "high",
                "description": "Float coal dust accumulation around Conveyor Transfer B violates 30 CFR 75.400 cleanup mandate.",
            },
            {
                "type": "Hydraulic Seal Seepage",
                "severity": "medium",
                "description": "Caterpillar D11 #4 tilt cylinder seal weeping ahead of scheduled 500-hour maintenance interval.",
            },
        ],
        "safety_recommendations": [
            "De-energize Conveyor Transfer B belt, vacuum loose coal, and apply inert rock dust to >= 80% incombustible content.",
            "Tag out Caterpillar D11 #4 for hydraulic cylinder rod seal replacement and track bolt torque check (1200 Nm).",
        ],
        "entities": {
            "equipment": ["Caterpillar D11", "Conveyor Transfer B"],
            "chemicals": ["float coal dust", "hydraulic fluid"],
            "locations": ["Pit 2", "Conveyor Transfer B"],
            "personnel": ["Maintenance Foreman", "Safety Inspector"],
            "dates": ["Pre-Shift Check"],
            "regulations": ["30 CFR 75.400"],
        },
        "tags": ["demo", "inspection", "violation", "equipment"],
        "chunks": [
            (
                "Conveyor Transfer B Float Dust Finding",
                "Fine float coal dust accumulated under Conveyor Transfer B tail rollers over two "
                "consecutive shifts. Automated belt spray nozzles were partially clogged with fines, "
                "creating an ignition hazard under 30 CFR 75.400 unless washed and rock-dusted immediately.",
            ),
            (
                "Caterpillar D11 Maintenance Deviation",
                "Caterpillar D11 tractor #4 logged minor tilt-cylinder hydraulic rod seal seepage at "
                "460 operating hours, ahead of the standard 500-hour scheduled service check. Torque "
                "checks on track shoe bolts must verify 1200 newton meters during workshop repair.",
            ),
        ],
    },
]


def _deterministic_fallback_vector(text: str) -> List[float]:
    """Produce a normalized 768-dim fallback vector when external embeddings fail."""
    digest = hashlib.sha256(text.encode("utf-8")).digest()
    raw = [((digest[i % len(digest)] / 255.0) - 0.5) for i in range(_EMBED_DIM)]
    norm = math.sqrt(sum(v * v for v in raw)) or 1.0
    return [v / norm for v in raw]


async def _embed_demo_chunks(texts: List[str]) -> List[List[float]]:
    """Use Gemini embeddings in prod, degrading gracefully to deterministic vectors."""
    try:
        vectors = await DocumentService()._embed_batch(texts)
    except Exception as exc:
        logger.warning("Demo seed batch embedding skipped (%s)", type(exc).__name__)
        vectors = [None] * len(texts)

    resolved: List[List[float]] = []
    for text, vec in zip(texts, vectors):
        if isinstance(vec, list) and len(vec) == _EMBED_DIM:
            resolved.append([float(x) for x in vec])
        else:
            resolved.append(_deterministic_fallback_vector(text))
    return resolved


async def seed_demo_workspace(db: Session, user_id: str) -> Dict[str, Any]:
    """
    Populate starter mining documents, chunks, compliance audit, and chat thread
    once for an empty workspace so guest demo visitors land on real data.
    """
    existing = db.query(Document).filter(Document.user_id == user_id).count()
    if existing > 0:
        return {
            "seeded": False,
            "reason": "workspace_not_empty",
            "documents": existing,
            "audits": 0,
            "sessions": 0,
        }

    now = datetime.now(timezone.utc).replace(tzinfo=None)

    all_chunk_texts = [
        f"{section}\n\n{body}"
        for spec in _SAMPLE_DOCS
        for section, body in spec["chunks"]
    ]
    embeddings = await _embed_demo_chunks(all_chunk_texts)
    embed_iter = iter(embeddings)

    created_docs: List[Document] = []
    for spec in _SAMPLE_DOCS:
        full_content = "\n\n".join(
            f"## {section}\n{body}" for section, body in spec["chunks"]
        )
        doc = Document(
            user_id=user_id,
            title=spec["title"],
            file_name=spec["slug"],
            file_size=len(full_content.encode("utf-8")),
            file_type="text/plain",
            file_url=spec["file_url"],
            status=DocumentStatus.COMPLETED,
            processed_at=now,
            content=full_content,
            page_count=1,
            total_pages=1,
            word_count=len(full_content.split()),
            category=spec["category"],
            subcategory=spec["subcategory"],
            classification_confidence=spec["classification_confidence"],
            summary=spec["summary"],
            key_points=spec["key_points"],
            safety_score=spec["safety_score"],
            compliance_status=spec["compliance_status"],
            hazards_detected=spec["hazards_detected"],
            safety_recommendations=spec["safety_recommendations"],
            entities=spec["entities"],
            tags=spec["tags"],
        )
        db.add(doc)
        db.flush()

        for idx, (section, body) in enumerate(spec["chunks"]):
            chunk_text = f"{section}\n\n{body}"
            db.add(
                DocumentEmbedding(
                    document_id=doc.id,
                    chunk_index=idx,
                    chunk_text=chunk_text,
                    embedding=next(embed_iter),
                    embedding_model="models/gemini-embedding-001",
                    section_title=section,
                    page_numbers=[1],
                    start_page=1,
                    end_page=1,
                )
            )
        created_docs.append(doc)

    reg_doc, vent_doc, haul_doc = created_docs

    audit = ComplianceAudit(
        user_id=user_id,
        title="MSHA 30 CFR Part 75 Cross-Check vs Shaft C & Pit 2 Operations",
        regulation_doc_id=reg_doc.id,
        operational_doc_ids=[str(vent_doc.id), str(haul_doc.id)],
        status=AuditStatus.COMPLETED,
        total_clauses=4,
        processed_clauses=4,
        compliant_count=2,
        gap_count=1,
        missing_count=1,
        not_applicable_count=0,
        overall_score=62.5,
        completed_at=now,
    )
    db.add(audit)
    db.flush()

    matrix_rows = [
        {
            "clause_index": 0,
            "section_title": "30 CFR 75.323 — Methane Withdrawal & Power Cut-Off",
            "clause_text": "At 1.5% methane, de-energize circuits and withdraw all non-essential personnel.",
            "status": "gap",
            "assessment": (
                "Shaft C Panel 4B reached 1.2% return-air methane (above the 1.0% adjustment trigger); "
                "airflow louvers were adjusted in 40 minutes, though automated brattice tear inspection logs need faster verification."
            ),
            "confidence": 0.91,
            "evidence_chunks": [
                {
                    "chunk_text": _SAMPLE_DOCS[1]["chunks"][0][1],
                    "document_title": vent_doc.title,
                    "page_numbers": [1],
                    "relevance_score": 0.93,
                }
            ],
            "recommendations": [
                "Inspect Panel 4B line brattice curtains at the start of every shift.",
            ],
        },
        {
            "clause_index": 1,
            "section_title": "DGMS CMR Reg. 153 — Shift Ventilation Log Sign-Off",
            "clause_text": "Shift ventilation and anemometer calibration logs must be signed within each shift window.",
            "status": "missing",
            "assessment": (
                "Anemometer calibration verification in Shaft C was delayed by 14 hours with missing supervisor counter-signature."
            ),
            "confidence": 0.94,
            "evidence_chunks": [
                {
                    "chunk_text": _SAMPLE_DOCS[1]["chunks"][1][1],
                    "document_title": vent_doc.title,
                    "page_numbers": [1],
                    "relevance_score": 0.90,
                }
            ],
            "recommendations": [
                "Enforce shift-end digital counter-signature before releasing next shift crew.",
            ],
        },
        {
            "clause_index": 2,
            "section_title": "30 CFR 75.400 — Float Coal Dust Cleanup",
            "clause_text": "Loose coal and float coal dust must not accumulate in active workings or conveyor transfers.",
            "status": "compliant",
            "assessment": (
                "Shaft C return workings met rock-dusting standards; Pit 2 Conveyor Transfer B has corrective washdown scheduled."
            ),
            "confidence": 0.85,
            "evidence_chunks": [
                {
                    "chunk_text": _SAMPLE_DOCS[2]["chunks"][0][1],
                    "document_title": haul_doc.title,
                    "page_numbers": [1],
                    "relevance_score": 0.88,
                }
            ],
            "recommendations": [],
        },
        {
            "clause_index": 3,
            "section_title": "Emergency Escapeway SCSR Cache Availability",
            "clause_text": "Maintain 1-hour SCSR caches at <= 30 minute intervals along escapeways.",
            "status": "compliant",
            "assessment": "Monthly inspection verified full 1-hour seal integrity across Shaft C SCSR caches.",
            "confidence": 0.96,
            "evidence_chunks": [
                {
                    "chunk_text": _SAMPLE_DOCS[1]["chunks"][1][1],
                    "document_title": vent_doc.title,
                    "page_numbers": [1],
                    "relevance_score": 0.92,
                }
            ],
            "recommendations": [],
        },
    ]

    for row in matrix_rows:
        db.add(ComplianceMatrixRow(audit_id=audit.id, **row))

    session = ChatSession(
        user_id=user_id,
        title="Shaft C Methane & Part 75 Audit",
        document_context=[str(doc.id) for doc in created_docs],
    )
    db.add(session)
    db.flush()

    db.add(
        ChatMessage(
            session_id=session.id,
            role="user",
            content="What methane levels trigger action under 30 CFR 75.323, and what did Shaft C report?",
            sources=[],
        )
    )
    db.add(
        ChatMessage(
            session_id=session.id,
            role="assistant",
            content=(
                "Under **30 CFR 75.323** [msha_part75_sample.txt, Page 1], ventilation adjustments are "
                "mandatory as soon as methane reaches **1.0 percent** in a return air split, and all "
                "personnel (except remediation crews) must withdraw and de-energize equipment at **1.5 percent**.\n\n"
                "In the Q3 **Shaft C** inspection [shaft_c_ventilation_audit.txt, Page 1], Panel 4B "
                "recorded a **1.2 percent** spike caused by torn line brattice — exceeding the 1.0% adjustment "
                "threshold until auxiliary louvers restored airflow."
            ),
            sources=[
                {
                    "document_id": str(reg_doc.id),
                    "document_title": reg_doc.title,
                    "chunk_text": _SAMPLE_DOCS[0]["chunks"][0][1],
                    "relevance_score": 0.96,
                    "page": 1,
                },
                {
                    "document_id": str(vent_doc.id),
                    "document_title": vent_doc.title,
                    "chunk_text": _SAMPLE_DOCS[1]["chunks"][0][1],
                    "relevance_score": 0.94,
                    "page": 1,
                },
            ],
            model_used="demo-seed",
            response_time_ms=120,
        )
    )

    db.commit()

    # Clear any cached empty dashboard stats if Redis is active.
    try:
        from app.core.redis_client import create_redis_client

        client = create_redis_client(decode_responses=True, socket_timeout=1)
        if client is not None:
            try:
                client.delete(f"dashboard_stats:{user_id}")
            finally:
                client.close()
    except Exception:
        pass

    return {
        "seeded": True,
        "documents": len(created_docs),
        "audits": 1,
        "sessions": 1,
    }
