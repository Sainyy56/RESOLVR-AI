
"""Configurable AI analyzer provider."""

import os


def create_analyzer():
    """Create the configured analyzer, or return None for offline mode."""

    provider = os.getenv("AI_PROVIDER", "none").strip().lower()

    if provider == "none":
        return None

    if provider == "gemini":
        model = os.getenv("AI_MODEL", "").strip()
        api_key = os.getenv("GEMINI_API_KEY", "").strip()

        if not model:
            raise ValueError("AI_MODEL is required when AI_PROVIDER=gemini.")

        if not api_key:
            raise ValueError("GEMINI_API_KEY is required when AI_PROVIDER=gemini.")

        # Import only when Gemini is selected.
        from .gemini_analysis import gemini_analyzer

        return gemini_analyzer(model=model, api_key=api_key)

    raise ValueError(f"Unsupported AI_PROVIDER: {provider}")
