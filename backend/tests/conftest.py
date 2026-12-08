"""Shared pytest defaults and sample domain text for MiningNiti tests."""

import os

import pytest

# Ensure test placeholder keys override .env so unmocked external calls never hit live APIs.
os.environ.setdefault("DATABASE_URL", "sqlite:///:memory:")
os.environ["GEMINI_API_KEY"] = "test-api-key-000000000000000000000000"
os.environ["GROQ_API_KEY"] = "test-groq-key-000000000000000000000000"
os.environ["MISTRAL_API_KEY"] = "test-mistral-key-000000000000000000"
os.environ["NVIDIA_API_KEY"] = "test-nvidia-key-0000000000000000000"
os.environ.setdefault("CLERK_JWKS_URL", "https://test.clerk.com/.well-known/jwks.json")
os.environ["REDIS_URL"] = ""

SAMPLE_PDF_TEXT = """
UNDERGROUND COAL MINE SAFETY PROTOCOL

1. VENTILATION REQUIREMENTS

All underground coal mines must maintain adequate ventilation to prevent the
accumulation of hazardous gases including methane (CH4), carbon monoxide (CO),
and hydrogen sulfide (H2S).

Minimum air velocity requirements per 30 CFR 75.321:
- Main intake airways: minimum 60 feet per minute
- Working sections: minimum 60,000 cubic feet per minute

2. PERSONAL PROTECTIVE EQUIPMENT

All personnel entering underground areas must wear:
- Approved hard hat with headlamp
- Self-rescuer device
- Safety boots with steel toe and anti-static properties

3. EMERGENCY EVACUATION

Evacuation routes must be clearly marked and tested quarterly.
Emergency drills must be conducted at least twice per year per MSHA regulation.
"""


@pytest.fixture
def sample_mining_text() -> str:
    return SAMPLE_PDF_TEXT
