import httpx
from app.core.config import settings

class LocalModel:
    """Optional local Ollama adapter. No external model is required for deterministic offline mode."""
    def generate(self, prompt: str) -> str:
        if not settings.ollama_enabled:
            return ""
        try:
            response = httpx.post(
                f"{settings.ollama_base_url.rstrip('/')}/api/generate",
                json={"model": settings.ollama_model, "prompt": prompt, "stream": False},
                timeout=settings.model_timeout_seconds,
            )
            response.raise_for_status()
            return response.json().get("response", "")
        except Exception:
            return ""
