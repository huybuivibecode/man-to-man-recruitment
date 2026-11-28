from __future__ import annotations

import json
import time
from typing import Any

import httpx
from google import genai
from google.genai import types

from app.config import Settings
from app.utils import parse_json_object


class LLMService:
    """Centralized LLM generation and Gemini embedding provider."""

    def __init__(self, settings: Settings) -> None:
        self.provider = settings.llm_provider
        self.gemini_model = settings.gemini_model
        self.model = (
            settings.gemini_model
            if self.provider == "gemini"
            else settings.mirai_model
        )
        self.base_url = settings.mirai_base_url.rstrip("/")
        self.api_key = settings.mirai_api_key
        self.google_client = genai.Client(api_key=settings.google_api_key)
        self.http = httpx.Client(timeout=httpx.Timeout(60.0, connect=15.0))

    def generate_json(
        self,
        system_prompt: str,
        payload: dict[str, Any],
        *,
        temperature: float = 0.1,
    ) -> dict[str, Any]:
        if self.provider == "gemini":
            return self._generate_json_gemini(system_prompt, payload, temperature)
        return self._generate_json_mirai(system_prompt, payload, temperature)

    def _generate_json_gemini(
        self,
        system_prompt: str,
        payload: dict[str, Any],
        temperature: float,
    ) -> dict[str, Any]:
        last_error: Exception | None = None
        for attempt, delay in enumerate((0, 2, 5), start=1):
            if delay:
                time.sleep(delay)
            try:
                response = self.google_client.models.generate_content(
                    model=self.gemini_model,
                    contents=json.dumps(payload, ensure_ascii=False, default=str),
                    config=types.GenerateContentConfig(
                        system_instruction=system_prompt,
                        temperature=temperature,
                        response_mime_type="application/json",
                    ),
                )
                return parse_json_object(str(response.text or ""))
            except Exception as error:
                last_error = error
                status_code = getattr(error, "code", None) or getattr(error, "status_code", None)
                if status_code not in {429, 500, 502, 503, 504} or attempt == 3:
                    break
        raise RuntimeError(f"Gemini generation failed: {last_error}") from last_error

    def _generate_json_mirai(
        self,
        system_prompt: str,
        payload: dict[str, Any],
        temperature: float,
    ) -> dict[str, Any]:
        if not self.api_key:
            raise RuntimeError("MIRAI_API_KEY is required when LLM_PROVIDER=mirai")
        request = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": json.dumps(payload, ensure_ascii=False, default=str)},
            ],
            "temperature": temperature,
            "response_format": {"type": "json_object"},
        }
        last_error: Exception | None = None
        for attempt, delay in enumerate((0, 2, 5), start=1):
            if delay:
                time.sleep(delay)
            try:
                response = self.http.post(
                    f"{self.base_url}/chat/completions",
                    headers={"Authorization": f"Bearer {self.api_key}"},
                    json=request,
                )
                if response.status_code in {429, 500, 502, 503, 504} and attempt < 3:
                    continue
                response.raise_for_status()
                body = response.json()
                content = body["choices"][0]["message"]["content"]
                if isinstance(content, list):
                    content = "".join(
                        str(item.get("text") or "") if isinstance(item, dict) else str(item)
                        for item in content
                    )
                return parse_json_object(str(content or ""))
            except (httpx.HTTPError, KeyError, IndexError, TypeError, ValueError) as error:
                last_error = error
                if attempt == 3:
                    break
        raise RuntimeError(f"MiraiAPI generation failed: {last_error}") from last_error

    def embed(self, text: str, model: str, task_type: str) -> list[float]:
        return self.embed_many([text], model, task_type)[0]

    def embed_many(self, texts: list[str], model: str, task_type: str) -> list[list[float]]:
        """Tạo nhiều vector trong một request để giảm rate-limit khi ingest JD."""
        if not texts or any(not text.strip() for text in texts):
            raise ValueError("Embedding texts must not be empty")
        response = None
        last_error: Exception | None = None
        for attempt, delay in enumerate((0, 8, 15, 30, 60, 60), start=1):
            if delay:
                time.sleep(delay)
            try:
                response = self.google_client.models.embed_content(
                    model=model,
                    contents=texts,
                    config=types.EmbedContentConfig(
                        task_type=task_type,
                        output_dimensionality=768,
                    ),
                )
                break
            except Exception as error:
                last_error = error
                status_code = getattr(error, "code", None) or getattr(error, "status_code", None)
                if status_code != 429 or attempt == 6:
                    raise
        if response is None:
            raise RuntimeError(f"Embedding failed after retries: {last_error}") from last_error
        if not response.embeddings or len(response.embeddings) != len(texts):
            raise RuntimeError("Gemini returned no embedding")
        vectors = [list(item.values) for item in response.embeddings]
        invalid = next((len(values) for values in vectors if len(values) != 768), None)
        if invalid is not None:
            raise RuntimeError(f"Expected 768 embedding values, received {invalid}")
        return vectors
