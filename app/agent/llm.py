"""Optional classification of ambiguous turns using only allowlisted signals."""

import httpx
from app.config import settings
from app.safety.redact import safe_features


def classify(text):
    words = safe_features(text)
    if not settings.llm_api_key or not words or settings.llm_provider != "gemini":
        return None
    prompt = (
        "Choose one delivery topic: prepaid, rto, reattempt, unknown. "
        "Return one label only. Signals: " + ", ".join(words)
    )
    try:
        result = (
            httpx.post(
                f"https://generativelanguage.googleapis.com/v1beta/models/{settings.llm_model}:generateContent",
                headers={"x-goog-api-key": settings.llm_api_key},
                json={"contents": [{"parts": [{"text": prompt}]}]},
                timeout=settings.llm_timeout_seconds,
            )
            .raise_for_status()
            .json()
        )
        label = result["candidates"][0]["content"]["parts"][0]["text"].strip()
        return label if label in {"prepaid", "rto", "reattempt"} else None
    except (httpx.HTTPError, LookupError, ValueError, TypeError):
        return None
