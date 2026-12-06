"""Cohere calls shared by the profile extraction, the matching and the letters.

Trial keys allow 1,000 calls a month: embeddings are cached in the database and batched by 96.
"""

from __future__ import annotations

import json
import time

import numpy as np

from jobs.config import get_settings


class LLM:
    def __init__(self, api_key: str | None = None):
        import cohere

        settings = get_settings()
        key = api_key or settings.cohere_api_key
        if not key:
            raise RuntimeError("COHERE_API_KEY manquante (voir .env.example)")
        self.client = cohere.ClientV2(api_key=key)
        self.chat_model = settings.chat_model
        self.embed_model = settings.embed_model
        self.calls = 0

    def _retry(self, call):
        from cohere.errors import TooManyRequestsError

        for attempt in range(4):
            try:
                self.calls += 1
                return call()
            except TooManyRequestsError:  # only rate limits: any other error would fail again
                if attempt == 3:
                    raise
                time.sleep(15 * (attempt + 1))

    def chat(self, prompt: str, schema: dict | None = None, temperature: float = 0.0) -> str:
        options = {"response_format": {"type": "json_object", "json_schema": schema}} if schema else {}
        response = self._retry(
            lambda: self.client.chat(
                model=self.chat_model,
                messages=[{"role": "user", "content": prompt}],
                temperature=temperature,
                **options,
            )
        )
        return response.message.content[0].text

    def chat_json(self, prompt: str, schema: dict, temperature: float = 0.0) -> dict:
        return json.loads(self.chat(prompt, schema, temperature))

    def embed(self, texts: list[str], kind: str) -> np.ndarray:
        """kind: "search_document" for offers, "search_query" for the profile."""
        vectors = []
        for start in range(0, len(texts), 96):
            batch = texts[start : start + 96]
            response = self._retry(
                lambda batch=batch: self.client.embed(
                    model=self.embed_model, texts=batch, input_type=kind, embedding_types=["float"]
                )
            )
            vectors += response.embeddings.float_
        out = np.array(vectors, dtype=np.float32)
        return out / np.linalg.norm(out, axis=1, keepdims=True)
