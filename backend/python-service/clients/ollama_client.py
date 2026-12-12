from typing import Optional, Dict, Any, Union
from core.config import settings
import httpx


class OllamaClient:
    def __init__(self, base_url: Optional[str] = None, timeout: float = 120.0):
        self.base_url = base_url or settings.ollama_url
        self.timeout = timeout
        self._client = httpx.AsyncClient(timeout=timeout)

    async def generate(
        self,
        prompt: str,
        model: Optional[str] = settings.ollama_model,
        format: Optional[Union[str, Dict[str, Any]]] = None,
        num_predict: Optional[int] = None,
        temperature: Optional[float] = None,
    ) -> str:
        payload: Dict[str, Any] = {
            "model": model,
            "prompt": prompt,
            "stream": False,
            "keep_alive": settings.ollama_keep_alive,
            "options": {
                "num_ctx": settings.ollama_num_ctx,
                "num_predict": num_predict if num_predict is not None else settings.ollama_num_predict,
            },
        }

        if format is not None:
            payload["format"] = format
        if temperature is not None:
            payload["options"]["temperature"] = temperature

        url = f"{self.base_url}/api/generate"

        response = await self._client.post(url, json=payload)
        response.raise_for_status()

        data = response.json()

        return data.get("response", "")

    async def close(self):
        await self._client.aclose()

    async def __aenter__(self):
        return self

    async def __aexit__(self, exc_type, exc, tb):
        await self.close()
