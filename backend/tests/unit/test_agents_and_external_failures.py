"""Unit tests for agents and external boundaries (LLM SDKs, JWKS HTTP, Supabase HTTP, Redis)."""

import json
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import httpx
import pytest

from app.agents.base import QuotaExceededError
from app.agents.classifier import ClassifierAgent
from app.agents.entity_extractor import EntityExtractorAgent
from app.agents.orchestrator import AgentOrchestrator
from app.agents.safety_analyzer import SafetyAnalyzerAgent
from app.core.exceptions import AuthenticationError
from app.core.security import JWKSClient
from app.services import analysis_cache, object_storage
from app.services.hybrid_search import generate_query_embedding

pytestmark = pytest.mark.unit

CLASSIFICATION_JSON = json.dumps(
    {
        "category": "safety_protocol",
        "subcategory": "ventilation",
        "confidence": 0.93,
        "reasoning": "Covers MSHA ventilation and PPE.",
    }
)
SAFETY_JSON = json.dumps(
    {
        "score": 82.0,
        "status": "compliant",
        "confidence": 0.88,
        "hazards": [
            {
                "type": "atmospheric",
                "severity": "medium",
                "description": "Methane buildup in Section C",
                "regulation": "30 CFR 75.323",
            }
        ],
        "recommendations": ["Add methane detectors"],
    }
)
ENTITIES_JSON = json.dumps(
    {
        "equipment": ["Caterpillar D11", "caterpillar d11", "Joy 12CM15"],
        "chemicals": ["methane (CH4)"],
        "locations": ["Section C"],
        "personnel": ["Safety Officer"],
        "dates": ["2024-01-15"],
        "regulations": ["30 CFR 75.323"],
    }
)
SUMMARY_JSON = json.dumps(
    {
        "summary": "Underground coal mining safety protocol.",
        "key_points": ["Methane < 1%", "Daily PPE inspection"],
        "action_items": ["Check detectors"],
        "confidence": 0.91,
    }
)


def make_openai_sdk_mock(payload: str = "", *, side_effect=None):
    """Stub only the external AsyncOpenAI SDK client boundary."""
    choice = SimpleNamespace(
        message=SimpleNamespace(content=payload), finish_reason="stop"
    )
    completion = SimpleNamespace(
        choices=[choice],
        usage=SimpleNamespace(prompt_tokens=100, completion_tokens=30),
    )
    chat_completions = SimpleNamespace(
        create=AsyncMock(side_effect=side_effect, return_value=completion)
    )
    return SimpleNamespace(chat=SimpleNamespace(completions=chat_completions))


async def test_classifier_and_safety_coerce_malformed_sdk_json(sample_mining_text):
    clf = ClassifierAgent()
    clf.client = make_openai_sdk_mock(
        json.dumps({"category": "unknown_xyz", "confidence": 0.5})
    )
    res = await clf.analyze(sample_mining_text)
    assert res["category"] == "other"

    safety = SafetyAnalyzerAgent()
    safety.client = make_openai_sdk_mock(
        json.dumps(
            {
                "hazards": [
                    "Unsecured conveyor",
                    {"type": "fire", "description": "No foam"},
                ]
            }
        )
    )
    coerced = await safety.analyze(sample_mining_text)
    assert len(coerced["hazards"]) == 2
    assert coerced["hazards"][0]["description"] == "Unsecured conveyor"


async def test_entity_extractor_dedups_and_handles_empty_sdk_json(sample_mining_text):
    agent = EntityExtractorAgent()
    agent.client = make_openai_sdk_mock(ENTITIES_JSON)
    res = await agent.analyze(sample_mining_text)
    assert res["equipment"] == ["Caterpillar D11", "Joy 12CM15"]
    assert res["entity_count"] == 7

    agent.client = make_openai_sdk_mock("{}")
    empty = await agent.analyze(sample_mining_text)
    assert empty["status"] == "error"
    assert empty["entity_count"] == 0


async def test_nvidia_nim_strips_think_tags_and_sets_extra_body(
    sample_mining_text, monkeypatch
):
    from app.config import settings

    monkeypatch.setattr(settings, "NVIDIA_API_KEY", "nvapi-test-key")
    monkeypatch.setattr(
        settings, "NVIDIA_MODEL", "nvidia/nemotron-3.5-super-vl-120b-a12b"
    )

    agent = EntityExtractorAgent()
    assert agent.provider == "nvidia"
    agent.client = make_openai_sdk_mock(
        f"<think>internal reasoning</think>\n{ENTITIES_JSON}"
    )

    res = await agent.analyze(sample_mining_text)
    assert "Caterpillar D11" in res["equipment"]
    assert agent.client.chat.completions.create.call_args.kwargs["extra_body"] == {
        "chat_template_kwargs": {"enable_thinking": False}
    }


@pytest.mark.parametrize(
    "provider_error",
    [
        "Error code: 429 - rate_limit_exceeded",
        "Error code: 402 - payment_required_error",
        "quota exceeded / RESOURCE_EXHAUSTED",
    ],
)
async def test_external_quota_errors_failover_then_raise(
    sample_mining_text, monkeypatch, provider_error
):
    from app.config import settings

    monkeypatch.setattr(settings, "NVIDIA_API_KEY", "nvapi-test-key")
    clf = ClassifierAgent()
    clf.client = make_openai_sdk_mock(side_effect=RuntimeError(provider_error))
    clf._fallback_client = make_openai_sdk_mock(CLASSIFICATION_JSON)

    ok = await clf.analyze(sample_mining_text)
    assert ok["category"] == "safety_protocol"
    assert clf._using_fallback is True

    clf._fallback_client = make_openai_sdk_mock(
        side_effect=RuntimeError("429 too many requests")
    )
    with pytest.raises(QuotaExceededError):
        await clf._generate_json("classify")


async def test_external_500_retries_and_orchestrator_degrades_gracefully(
    sample_mining_text, monkeypatch
):
    monkeypatch.setattr("app.agents.base.asyncio.sleep", AsyncMock())

    orchestrator = AgentOrchestrator()
    orchestrator.classifier.client = make_openai_sdk_mock(CLASSIFICATION_JSON)
    orchestrator.safety_analyzer.client = make_openai_sdk_mock(SAFETY_JSON)
    orchestrator.entity_extractor.client = make_openai_sdk_mock(ENTITIES_JSON)
    orchestrator.summarizer.client = make_openai_sdk_mock(
        side_effect=RuntimeError("HTTP 500 upstream server error")
    )

    result = await orchestrator.analyze_document(sample_mining_text)
    assert result["classification"]["category"] == "safety_protocol"
    assert result["safety"]["score"] == 82.0
    assert result["summary"]["status"] == "error"


async def test_analysis_cache_redis_boundary_hit_and_connection_error(
    sample_mining_text, monkeypatch
):
    class _StubRedis:
        def __init__(self, fail: bool = False):
            self.data = {}
            self.fail = fail

        def get(self, key):
            if self.fail:
                raise ConnectionError("redis unreachable")
            return self.data.get(key)

        def setex(self, key, ttl, val):
            if self.fail:
                raise ConnectionError("redis unreachable")
            self.data[key] = val

    monkeypatch.setattr(analysis_cache, "_client", _StubRedis())

    orchestrator = AgentOrchestrator()
    orchestrator.classifier.client = make_openai_sdk_mock(CLASSIFICATION_JSON)
    orchestrator.safety_analyzer.client = make_openai_sdk_mock(SAFETY_JSON)
    orchestrator.entity_extractor.client = make_openai_sdk_mock(ENTITIES_JSON)
    orchestrator.summarizer.client = make_openai_sdk_mock(SUMMARY_JSON)

    first = await orchestrator.analyze_document(sample_mining_text)
    assert first["metadata"]["cache_hit"] is False

    for a in (
        orchestrator.classifier,
        orchestrator.safety_analyzer,
        orchestrator.entity_extractor,
        orchestrator.summarizer,
    ):
        a.client = make_openai_sdk_mock(
            side_effect=AssertionError("LLM called on cache hit")
        )

    second = await orchestrator.analyze_document(sample_mining_text)
    assert second["metadata"]["cache_hit"] is True

    monkeypatch.setattr(analysis_cache, "_client", _StubRedis(fail=True))
    assert analysis_cache.get_cached_analysis(sample_mining_text) is None
    assert analysis_cache.set_cached_analysis(sample_mining_text, first) is False


@pytest.mark.parametrize(
    "handler",
    [
        lambda req: httpx.Response(500, json={"error": "clerk down"}),
        lambda req: (_ for _ in ()).throw(httpx.ReadTimeout("timed out")),
    ],
)
async def test_clerk_jwks_http_failure_raises_auth_error(handler):
    real_async_client = httpx.AsyncClient
    transport = httpx.MockTransport(handler)
    client = JWKSClient("https://clerk.example.com/.well-known/jwks.json")

    with patch(
        "app.core.security.httpx.AsyncClient",
        side_effect=lambda *a, **kw: real_async_client(transport=transport, **kw),
    ):
        with pytest.raises(AuthenticationError):
            await client.get_signing_key("kid-1")


@pytest.mark.parametrize(
    ("status_code", "expected_ok"),
    [(200, True), (429, False), (500, False)],
)
async def test_supabase_storage_put_object_http_responses(
    monkeypatch, status_code, expected_ok
):
    from app.config import settings

    monkeypatch.setattr(settings, "SUPABASE_URL", "https://proj.supabase.co")
    monkeypatch.setattr(settings, "SUPABASE_SERVICE_KEY", "svc-secret")

    real_async_client = httpx.AsyncClient
    transport = httpx.MockTransport(lambda req: httpx.Response(status_code, json={}))
    with patch(
        "app.services.object_storage.httpx.AsyncClient",
        side_effect=lambda *a, **kw: real_async_client(transport=transport, **kw),
    ):
        ok = await object_storage.put_object("doc.pdf", b"%PDF-1.4", "application/pdf")
    assert ok is expected_ok


async def test_supabase_storage_timeout_tolerant(monkeypatch):
    from app.config import settings

    monkeypatch.setattr(settings, "SUPABASE_URL", "https://proj.supabase.co")
    monkeypatch.setattr(settings, "SUPABASE_SERVICE_KEY", "svc-secret")

    real_async_client = httpx.AsyncClient

    def timeout_handler(req):
        raise httpx.TimeoutException("storage timeout")

    transport = httpx.MockTransport(timeout_handler)
    with patch(
        "app.services.object_storage.httpx.AsyncClient",
        side_effect=lambda *a, **kw: real_async_client(transport=transport, **kw),
    ):
        assert await object_storage.get_object("doc.pdf") is None
        assert await object_storage.delete_object("doc.pdf") is None


async def test_generate_query_embedding_handles_gemini_sdk_failure():
    with patch(
        "google.generativeai.embed_content",
        side_effect=RuntimeError("Gemini 429 RESOURCE_EXHAUSTED"),
    ):
        assert await generate_query_embedding("methane limit") == []
