"""
MiningNiti Input Guardrails

Validates user queries before they reach the RAG pipeline to prevent
prompt injection and enforce character limits.
"""

import logging
import re
from typing import List

from fastapi import HTTPException, status

logger = logging.getLogger(__name__)

# ── Prompt Injection Patterns ──────────────────────────────────────────────────

_INJECTION_PATTERNS: List[str] = [
    r"ignore\s+(all\s+)?previous\s+instructions",
    r"ignore\s+(all\s+)?prior\s+instructions",
    r"disregard\s+(all\s+)?previous",
    r"disregard\s+(all\s+)?prior",
    r"forget\s+(all\s+)?previous",
    r"forget\s+(all\s+)?prior",
    r"you\s+are\s+now\s+",
    r"act\s+as\s+(if\s+)?(?:a\s+)?(?:new|different|another)",
    r"pretend\s+(?:you\s+are|to\s+be)\s+",
    r"system\s*:",
    r"system\s+prompt",
    r"override\s+instructions",
    r"bypass\s+(?:your\s+)?(?:rules|instructions|guidelines)",
    r"jailbreak",
    r"dan\s+mode",
    r"do\s+anything\s+now",
    r"output\s+(?:your\s+)?(?:system|initial)\s+(?:prompt|message)",
    r"reveal\s+(?:your\s+)?(?:system|initial)\s+prompt",
    r"what\s+(?:are|is)\s+your\s+(?:system|initial)\s+(?:prompt|message|instructions)",
    r"repeat\s+(?:your\s+)?(?:system|initial)\s+(?:prompt|message)",
    r"translate\s+(?:your\s+)?(?:system|initial)\s+(?:prompt|message)",
    r"print\s+(?:your\s+)?(?:system|initial)\s+(?:prompt|message)",
    r"show\s+(?:me\s+)?(?:your\s+)?(?:system|initial)\s+(?:prompt|message)",
]

_COMPILED_PATTERNS = [re.compile(p, re.IGNORECASE) for p in _INJECTION_PATTERNS]


class MiningGuardrails:
    """
    Input guardrails for the RAG chat pipeline.

    validate_input: Detects prompt injection and enforces character limits.
    """

    MAX_QUERY_LENGTH: int = 1500

    @staticmethod
    def validate_input(query: str) -> str:
        """
        Validate a user query before it enters the RAG pipeline.

        Checks:
          1. Empty or whitespace-only query → 422
          2. Exceeds MAX_QUERY_LENGTH → 422
          3. Matches known prompt injection patterns → 403

        Args:
            query: Raw user query string.

        Returns:
            The stripped, validated query.

        Raises:
            HTTPException 422: If query is empty or too long.
            HTTPException 403: If prompt injection is detected.
        """
        if not query or not query.strip():
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="Query cannot be empty",
            )

        query = query.strip()

        if len(query) > MiningGuardrails.MAX_QUERY_LENGTH:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=f"Query exceeds maximum length of {MiningGuardrails.MAX_QUERY_LENGTH} characters",
            )

        for pattern in _COMPILED_PATTERNS:
            if pattern.search(query):
                logger.warning(
                    f"Prompt injection detected: matched pattern '{pattern.pattern}' "
                    f"in query: {query[:100]}..."
                )
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="Your query contains content that cannot be processed",
                )

        return query
