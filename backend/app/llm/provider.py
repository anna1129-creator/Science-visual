"""AI 언어 모델 공급자: anthropic(Claude) 또는 google(Gemini).

SVS_LLM_PROVIDER 로 정하고, 없으면 Claude 키가 있으면 anthropic, Gemini 키만 있으면 google.
모델: anthropic = SVS_PAPER_MODEL(기본 claude-opus-5-5), google = SVS_GOOGLE_TEXT_MODEL(기본 gemini-4-hydrogen).
"""

import os

GOOGLE_DEFAULT = "gemini-4-hydrogen"


def anthropic_key() -> bool:
    return bool(os.getenv("ANTHROPIC_API_KEY") or os.getenv("ANTHROPIC_AUTH_TOKEN"))


def google_key() -> bool:
    return bool(os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY"))


def current(anthropic_model: str) -> tuple[str, str]:
    """(공급자, 모델)."""
    chosen = (os.getenv("SVS_LLM_PROVIDER") or "").strip().lower()
    if chosen not in ("anthropic", "google"):
        chosen = "anthropic" if anthropic_key() or not google_key() else "google"
    model = anthropic_model if chosen == "anthropic" else (os.getenv("SVS_GOOGLE_TEXT_MODEL") or GOOGLE_DEFAULT)
    return chosen, model


def key_configured(provider: str) -> bool:
    return anthropic_key() if provider == "anthropic" else google_key()
