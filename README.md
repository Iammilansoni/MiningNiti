<div align="center">

```
 ███╗   ███╗██╗███╗   ██╗██╗███╗   ██╗ ██████╗     ███╗   ██╗██╗████████╗██╗
 ████╗ ████║██║████╗  ██║██║████╗  ██║██╔════╝     ████╗  ██║██║╚══██╔══╝██║
 ██╔████╔██║██║██╔██╗ ██║██║██╔██╗ ██║██║  ███╗    ██╔██╗ ██║██║   ██║   ██║
 ██║╚██╔╝██║██║██║╚██╗██║██║██║╚██╗██║██║   ██║    ██║╚██╗██║██║   ██║   ██║
 ██║ ╚═╝ ██║██║██║ ╚████║██║██║ ╚████║╚██████╔╝    ██║ ╚████║██║   ██║   ██║
 ╚═╝     ╚═╝╚═╝╚═╝  ╚═══╝╚═╝╚═╝  ╚═══╝ ╚═════╝     ╚═╝  ╚═══╝╚═╝   ╚═╝   ╚═╝
```

### Multi-Agent Document Intelligence & Hybrid RAG Platform for Mining Compliance

[![CI Pipeline](https://github.com/Iammilansoni/MiningNiti/actions/workflows/ci.yml/badge.svg)](https://github.com/Iammilansoni/MiningNiti/actions/workflows/ci.yml)
[![Python](https://img.shields.io/badge/Python-3.14+-3776AB?style=for-the-badge&logo=python&logoColor=white)](https://python.org)
[![uv](https://img.shields.io/badge/uv-Package_Manager-DE5FE9?style=for-the-badge&logo=uv&logoColor=white)](https://docs.astral.sh/uv/)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.128+-009688?style=for-the-badge&logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com)
[![Next.js](https://img.shields.io/badge/Next.js-16+-000000?style=for-the-badge&logo=next.js&logoColor=white)](https://nextjs.org)
[![Supabase pgvector](https://img.shields.io/badge/Supabase-pgvector-3FCF8E?style=for-the-badge&logo=supabase&logoColor=white)](https://supabase.com)
[![License](https://img.shields.io/badge/License-MIT-22c55e?style=for-the-badge)](LICENSE)

[**Live App (`miningniti.vercel.app`)**](https://miningniti.vercel.app)

[Overview](#overview) · [Project History](#project-history) · [Live Demo](#live-demo) · [Engineering Decisions](#key-engineering-decisions) · [Architecture](#architecture) · [Quick Start](#quick-start) · [Evaluation & Testing](#evaluation--testing) · [Trade-offs](#trade-offs--known-limitations) · [API & Structure](#api--project-structure)

---

<table>
  <tr>
    <td align="center" width="520">
      <img src="https://img.shields.io/badge/Smart_India_Hackathon_2023-National_Winner-FFD700?style=for-the-badge&labelColor=1a1a2e" /><br/>
      <strong>Ministry of Coal problem statement</strong><br/>
      <sub>Recognized by Coal India Limited &amp; CMPDI<br/>
      See <a href="#project-history">Project history</a> — the 2023 winning entry was a<br/>
      separate team prototype; this repository is an independent rebuild.</sub>
    </td>
  </tr>
</table>

</div>

---

## Overview

**MiningNiti** is a full-stack AI backend and document intelligence workspace built for mining safety regulations (MSHA, DGMS, OSHA), operational SOPs, and incident reports. It parses PDFs, DOCX files, text, and scanned images, runs a concurrent multi-agent analysis pipeline on upload, indexes chunks into PostgreSQL (`pgvector` + full-text), serves citation-backed SSE chat over hybrid retrieval with cross-encoder reranking, and cross-checks operational documents clause-by-clause against regulations.

### Project history

Started as a team prototype that won **Smart India Hackathon 2023** (Ministry of Coal, judged by CMPDI). This repository is a ground-up solo rebuild started in **June 2025** with FastAPI, pgvector hybrid search, and Next.js — replacing the original LangChain/FAISS prototype and deployed on free-tier infrastructure.

---

## Live Demo

<sub>Frontend is hosted on Vercel and the FastAPI backend runs on a free-tier HuggingFace Docker Space (kept warm by a scheduled ping; cold starts after idle take ~30–60s). Every recording below was captured against the live deployment.</sub>

### Multi-Agent Document Pipeline
<div align="center">

![Uploading a document and watching the multi-agent pipeline classify, extract entities, and summarize it](docs/assets/multi-agent-demo.gif)

<sub><i>Upload → Classifier runs first, then Safety Analyzer, Entity Extractor, and Summarizer execute in parallel with schema-validated output.</i></sub>

</div>

### Compliance Auto-Auditor & Citation-Grounded RAG Chat
<table>
  <tr>
    <td width="50%" valign="top">
      <img src="docs/assets/compliance-demo.gif" alt="Clause-by-clause compliance audit with cited evidence" />
      <p align="center"><b>Compliance Auto-Auditor</b><br/><sub>Evaluates each clause as <code>compliant</code>, <code>gap</code>, or <code>missing</code> with cited evidence (excluding definitions via <code>not_applicable</code> and isolating quota/LLM faults as <code>error</code>).</sub></p>
    </td>
    <td width="50%" valign="top">
      <img src="docs/assets/rag-chat-demo.gif" alt="Hybrid RAG streaming answer with document and page citations" />
      <p align="center"><b>Hybrid RAG Chat (SSE)</b><br/><sub>Hybrid retrieval + Cross-Encoder reranking, token streaming, and strict <code>[FileName, Page X]</code> grounding (explicitly refuses unsupported claims).</sub></p>
    </td>
  </tr>
  <tr>
    <td width="50%" valign="top">
      <img src="docs/assets/document-chat-demo.gif" alt="In-document scoped AI chat with page citations" />
      <p align="center"><b>Document-Scoped Chat</b><br/><sub>Runs the same retrieval pipeline filtered to a single open document inside the viewer.</sub></p>
    </td>
    <td width="50%" valign="top">
      <img src="docs/assets/dashboard.jpg" alt="Dashboard with KPI grid, safety score, and recent documents" />
      <p align="center"><b>Analytics &amp; Registry</b><br/><sub>Real-time job polling, safety scores, entity breakdown, and audit trail (see also <a href="docs/assets/documents.jpg">documents view</a>).</sub></p>
    </td>
  </tr>
</table>

---

## Key Engineering Decisions

- **Direct `asyncio.gather()` orchestration:** `ClassifierAgent` runs first so document category informs downstream prompts, then `SafetyAnalyzer`, `EntityExtractor`, and `Summarizer` run concurrently with Pydantic v2 schema validation and per-agent error isolation.
- **Provider failover & Redis caching:** Agents fall back between Groq, NVIDIA NIM, and Mistral on rate limits, and Redis caches complete analyses by `SHA-256(text) + PIPELINE_VERSION` while refusing to cache failed or degraded runs.
- **PostgreSQL full-text + pgvector RRF:** Switched the lexical arm from `pg_trgm` (which silently missed long chunks) to a `STORED` `tsvector` GIN index (`ts_rank_cd`) fused with cosine vector search and MiniLM cross-encoder reranking.
- **Table-aware chunking & 768-dim embeddings:** Splits Markdown tables under `MAX_CHUNK_CHARS=4000` with repeated headers and uses `output_dimensionality=768` so `gemini-embedding-001` fits `pgvector` cleanly.
- **Shared chat lifecycle & security checks:** Both `/chat/send` and `/chat/stream` share `prepare_turn()` / `finalize_turn()` with prompt-injection checks, bounded 6-turn history, Clerk RS256 JWKS verification, SSRF checks, and startup advisory-lock job recovery.

---

## Architecture

### System Overview

```mermaid
flowchart LR
    UI["Next.js 16 UI"] <-->|"JWT"| Clerk["Clerk RS256"]
    UI -->|"HTTPS / SSE"| API["FastAPI Gateway"]
    API --- Guard["JWKS · Rate Limit · SSRF · Lock Recovery"]

    API -->|"/upload"| Ingest["Extract · OCR · Chunk"]
    Ingest --> Clf["Classifier"]
    Clf --> Agents["Safety · Entities · Summary"]
    Ingest --> Blob[("Supabase Storage")]
    Clf <-->|"SHA-256"| Redis[("Upstash Redis")]

    API -->|"/chat/stream"| Prep["Guardrails + Query Embed"]
    Prep --> Hyb["Hybrid Search + RRF"]
    Hyb --> Rerank["MiniLM Rerank to SSE"]

    API -->|"/compliance"| Filter["Clause Filter"]
    Filter --> Auditor["Compliance Auditor"]

    Ingest -->|"768d Vectors"| PG[("PostgreSQL 16 + pgvector + GIN")]
    Hyb <-->|"Cosine + FTS"| PG
    Auditor <-->|"Matrix"| PG

    Agents --> AI["Groq · NVIDIA NIM · Mistral · Gemini"]
    Rerank --> AI
    Auditor --> AI
    AI -.-> LS["LangSmith"]
```

### Multi-Agent AI Pipeline

```mermaid
flowchart LR
    Up["Upload / URL (SSRF Guard)"] --> Ext["BaseExtractor + OCR (12K+3K window)"]
    Ext --> Q["asyncio.Queue Worker"]
    Q --> Cache{"Redis SHA-256 Cache"}
    Cache -->|"Complete Hit"| Save["Return Stored Analysis (0 LLM calls)"]
    Cache -->|"Miss / Degraded"| Clf["1. Classifier (Groq <-> NVIDIA NIM)"]

    Clf -->|"Category"| Saf["2a. Safety (Mistral)"]
    Clf -->|"Category"| Ent["2b. Entities (NVIDIA NIM <-> Groq)"]
    Clf -->|"Category"| Sum["2c. Summary (NVIDIA NIM <-> Groq)"]

    Saf --> Val["Pydantic v2 Validation + Fault Isolation"]
    Ent --> Val
    Sum --> Val
    Val -->|"Only Complete Runs"| Cache
    Val --> DB[("PostgreSQL + degraded_sections")]

    AuditReq["On-Demand Compliance Audit"] --> Filter["Clause Boilerplate Filter (not_applicable)"]
    Filter --> Aud["5. Compliance Auditor (Groq <-> NVIDIA NIM)"]
    Aud -->|"5-clause batch + error isolation"| DB
```

### Hybrid RAG Architecture

```mermaid
flowchart LR
    Doc["PDF / DOCX / OCR + Tables"] --> Chk["Table-Safe Chunker (<=4000 chars)"]
    Chk --> Emb["Gemini Batch Embed (100/call · 768d)"]
    Emb --> Store[("pgvector HNSW + STORED tsvector GIN")]

    Q["User Query (/chat/stream)"] --> Guard["Guardrails (<=1500 chars) + 6-Turn History"]
    Guard --> QVec["Gemini Query Embed (768d)"]
    QVec --> Vec["Vector Arm (pgvector Cosine >= 0.25)"]
    QVec --> Lex["Lexical Arm (ts_rank_cd Full-Text)"]
    Store --> Vec
    Store --> Lex

    Vec --> RRF["Reciprocal Rank Fusion (k=60)"]
    Lex --> RRF
    RRF -->|"Top-20"| Mini["Cross-Encoder (MiniLM-L-6-v2)"]
    Mini -->|"Top-5"| LLM["Groq gpt-oss-120b SSE Stream"]
    LLM --> Save["Save Turn Before done + [File, Page X]"]
```

### Tech Stack

| Layer | Technologies |
|---|---|
| **Backend** | Python 3.14+, `uv`, FastAPI, Pydantic v2, SQLAlchemy 2.0, Alembic, `slowapi`, Gunicorn/Uvicorn |
| **AI & Retrieval** | Groq (`openai/gpt-oss-120b`), NVIDIA NIM (`nvidia/nemotron-3.5-super-vl-120b-a12b`), Mistral (`magistral-small-latest`), Google Gemini (`gemini-embedding-001`, eval judge `gemini-3.7-flash`), `sentence-transformers` (`ms-marco-MiniLM-L-6-v2`), LangSmith |
| **Data & Auth** | Supabase PostgreSQL 16 (`pgvector`, `pg_trgm`), Upstash Redis, Supabase Storage, Clerk (RS256 JWKS) |
| **Frontend** | Next.js 16 (App Router, Turbopack), React 19, TypeScript, Tailwind CSS v4, shadcn/ui, TanStack React Query, Zustand, Recharts, `react-pdf` |
| **CI/CD** | GitHub Actions (`uv` lint/test/eval, `next build`, Docker build validation, auto-deploy to HuggingFace Spaces) + Vercel |

---

## Quick Start

### Prerequisites

- **Docker & Docker Compose** (easiest full-stack local setup), **or** for manual runs: **Python 3.14+**, [**uv**](https://docs.astral.sh/uv/), and **Node.js 24+** (`frontend/.nvmrc`).
- For local OCR without Docker: `tesseract-ocr` and `poppler`.
- Free API accounts: PostgreSQL with `pgvector` (or Supabase), Clerk, Gemini, Groq, and Mistral (plus optional NVIDIA NIM, Redis, and Supabase Storage).

### 1. Configure Environment

```bash
git clone https://github.com/Iammilansoni/MiningNiti.git
cd MiningNiti

cp backend/.env.example backend/.env
cp frontend/.env.example frontend/.env.local
```

### 2. Run with Docker Compose (Recommended)

```bash
docker compose up -d
```

Starts PostgreSQL (`pgvector/pgvector:pg16`), Redis, FastAPI backend (`http://localhost:8000`), and Next.js frontend (`http://localhost:3000`), automatically running migrations via `scripts.migrate`.

### 3. Manual Setup (`uv` + Next.js)

```bash
# Backend
cd backend
uv sync
uv run python -m scripts.migrate     # applies Alembic migrations & creates HNSW/GIN indexes
uv run uvicorn app.main:app --reload --port 8000
```

```bash
# Frontend
cd frontend
npm install
npm run dev
```

<details>
<summary><b>Environment Variables Reference</b> (full comments in <code>backend/.env.example</code> &amp; <code>frontend/.env.example</code>)</summary>

| Variable | Side | Required | Purpose |
|---|---|---|---|
| `DATABASE_URL` | Backend | Yes | PostgreSQL + `pgvector` URI (use Supabase Transaction Pooler port `6543` in prod) |
| `GEMINI_API_KEY` | Backend | Yes | Gemini embeddings (`gemini-embedding-001`) and eval judge |
| `GROQ_API_KEY` | Backend | Yes | Classifier, Compliance Auditor, and RAG chat generation |
| `MISTRAL_API_KEY` | Backend | Yes | Safety Analyzer agent (`magistral-small-latest`) |
| `CLERK_JWKS_URL` | Backend | Yes | Clerk JWKS endpoint for RS256 JWT verification |
| `NVIDIA_API_KEY` / `NVIDIA_MODEL` | Backend | Recommended | Entity Extractor, Summarizer, and Groq quota failover via NVIDIA NIM (`nvidia/nemotron-3.5-super-vl-120b-a12b`; app boots without it) |
| `CLERK_AUTHORIZED_PARTIES` | Backend | Recommended | JSON list of allowed frontend `azp` origins |
| `CORS_ORIGINS` / `CORS_ORIGIN_REGEX` | Backend | Recommended | Allowed browser origins for self-hosted deployments |
| `REDIS_URL` | Backend | Optional | Content-addressed analysis cache (`rediss://` for Upstash TLS — no `?tls=true`) |
| `SUPABASE_URL`, `SUPABASE_SERVICE_KEY`, `SUPABASE_STORAGE_BUCKET` | Backend | Optional | Durable upload storage across container restarts (falls back to local disk) |
| `NEXT_PUBLIC_API_BASE_URL` | Frontend | Yes | FastAPI base URL (no trailing slash) |
| `NEXT_PUBLIC_CLERK_PUBLISHABLE_KEY`, `CLERK_SECRET_KEY` | Frontend | Yes | Clerk frontend auth keys (`CLERK_SECRET_KEY` stays server-side only) |

</details>

---

## Evaluation & Testing

The backend test suite has **91 core tests** across offline unit & external-boundary checks (39), real FastAPI + PostgreSQL integration tests (48), and retrieval metric checks (4), plus a 6-test corpus retrieval gate (`-m retrieval`) and optional Gemini-judged RAG checks:

```bash
cd backend

# Offline unit & metric checks
uv run pytest tests/unit/ tests/eval/test_retrieval_metrics.py -v

# Formatting & import checks
uv run black --check app/ tests/
uv run isort --check-only app/ tests/

# PostgreSQL + pgvector suites (start postgres container first)
docker compose up -d postgres
uv run pytest tests/integration/ -v -m integration
uv run pytest tests/eval/test_retrieval_eval.py -v -m retrieval

# Optional Gemini-judged generation eval (needs live API keys)
uv run pytest tests/eval/test_rag_eval.py -v -m synthetic
```

### Retrieval Quality Check

Evaluated in CI against a 130-chunk mining corpus (`12` queries) using `all-MiniLM-L6-v2` so retrieval regressions fail builds without external API keys:

| Metric | What It Checks | CI Floor | Measured |
|---|---|---|---|
| **Hit Rate@5** | Any relevant chunk in top 5 | `0.90` | `1.000` |
| **MRR** | Rank of first relevant hit | `0.75` | `1.000` |
| **Recall@5** | Fraction of relevant chunks surfaced | `0.85` | `0.958` |
| **nDCG@5** | Clustering relevant hits at top ranks | `0.75` | `0.968` |

---

## Trade-offs & Known Limitations

- **Sync SQLAlchemy sessions:** Database calls use synchronous sessions, keeping the setup simple on a single worker while bounding per-worker concurrency.
- **In-process background queue:** Document and compliance jobs run on semaphore-bounded `asyncio.Queue` workers rather than Celery, so queued jobs don't span multiple replicas (interrupted rows recover on restart via Postgres advisory locks).
- **Document context windowing:** Upload agents read the document head + tail (`~15K` chars); full-document questions use chunked RAG retrieval.
- **Supported formats:** PDF, DOCX, TXT, and images (PNG, JPEG, WEBP) up to 50 MB.

---

## API & Project Structure

Interactive Swagger & ReDoc schemas are served at `/docs` and `/redoc`. See [ARCHITECTURE.md](ARCHITECTURE.md) for deeper system notes.

<details>
<summary><b>Click to expand REST Endpoints (<code>/api/v1</code>) &amp; Repository Layout</b></summary>

### Endpoints
- **Root / Health:** `GET /`, `GET /health` (static probe), `GET /api/v1/`, `GET /api/v1/health` (DB, Redis, 1-token LLM probes), `GET /api/v1/health/providers`
- **Documents & Upload:** `POST /api/v1/upload`, `GET /api/v1/documents`, `POST /api/v1/documents`, `GET /api/v1/documents/{id}`, `GET /api/v1/documents/{id}/file`, `GET /api/v1/documents/{id}/analysis`, `POST /api/v1/documents/{id}/reanalyze`, `DELETE /api/v1/documents/{id}`
- **Chat & RAG:** `GET/POST /api/v1/chat/sessions`, `GET/PATCH/DELETE /api/v1/chat/sessions/{id}`, `POST /api/v1/chat/send`, `POST /api/v1/chat/stream` (SSE)
- **Compliance Audits:** `GET/POST /api/v1/compliance/audits`, `GET/DELETE /api/v1/compliance/audits/{id}`, `GET /api/v1/compliance/audits/{id}/export`
- **Search, Analytics, Prompts, Jobs, Demo & Profile:** `GET /api/v1/search?q=`, `GET /api/v1/analytics/{dashboard,documents,safety,violations}`, `GET/POST /api/v1/prompts`, `GET/PUT/DELETE /api/v1/prompts/{id}`, `GET /api/v1/jobs`, `GET /api/v1/jobs/{id}`, `POST /api/v1/demo/seed`, `GET/PUT /api/v1/user/profile`

### Repository Layout
```
MiningNiti/
├── backend/
│   ├── app/
│   │   ├── agents/          # Orchestrator + 5 specialized Pydantic-validated agents
│   │   ├── api/v1/          # FastAPI routers (documents, upload, chat, compliance, search, analytics, jobs, prompts, demo, user, health)
│   │   ├── core/            # Clerk JWKS auth, SSRF guard, Redis TLS helper, exceptions
│   │   ├── db/              # SQLAlchemy session + pgvector/GIN index bootstrap
│   │   ├── models/          # ORM models (Document, DocumentEmbedding, ChatSession, ComplianceAudit, CustomPrompt, AuditLog, User)
│   │   ├── schemas/         # Pydantic v2 schemas
│   │   └── services/        # Hybrid search, reranker, extractors, chunker, cache, storage, queue, guardrails, compliance
│   ├── alembic/             # Database migrations
│   ├── scripts/             # Startup migration & helper scripts
│   ├── tests/               # unit/ (39), integration/ (48), eval/ (metrics + retrieval + synthetic)
│   ├── pyproject.toml       # uv project config, CPU PyTorch index, lint settings
│   ├── uv.lock              # Locked Python 3.14 dependency graph
│   ├── Dockerfile           # Multi-stage production container
│   └── Dockerfile.hf        # HuggingFace Spaces container
├── frontend/
│   └── src/                 # Next.js 16 App Router (app/, components/, hooks/, lib/, providers/, stores/, styles/)
├── .github/workflows/       # CI (ci.yml) & HuggingFace Spaces CD (deploy.yml)
├── docker-compose.yml       # Local full-stack dev orchestration
├── docker-compose.prod.yml  # Self-hosted production stack
└── ARCHITECTURE.md          # Architectural deep dive
```

</details>

---

## Contributing & License

PRs are welcome: run `uv run black --check app/ tests/`, `uv run isort --check-only app/ tests/`, and `uv run pytest tests/unit/ -v -m unit` on `backend/`, plus `npm run lint` on `frontend/`.

Licensed under the **MIT License** — see [LICENSE](LICENSE).

<div align="center">

Built by [**Milan Soni**](https://github.com/Iammilansoni) · [![LinkedIn](https://img.shields.io/badge/LinkedIn-sonimilan-0A66C2?style=flat-square&logo=linkedin&logoColor=white)](https://www.linkedin.com/in/sonimilan/) · [![Twitter](https://img.shields.io/badge/@Iammilansoni-1DA1F2?style=flat-square&logo=twitter&logoColor=white)](https://twitter.com/Iammilansoni)

</div>
