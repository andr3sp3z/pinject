"""OpenRouter provider implementation."""

import time
from typing import Any

import httpx

from .base import Provider, ProviderResponse, RateLimitError


class OpenRouterProvider(Provider):
    """OpenRouter API provider for LLM access."""

    def __init__(self, api_key: str):
        """
        Initialize the OpenRouter provider.

        Args:
            api_key: The OpenRouter API key.
        """
        self.api_key = api_key
        self.base_url = "https://openrouter.ai/api/v1"

    async def send_message(
        self, system_prompt: str, user_message: str, model: str
    ) -> ProviderResponse:
        """
        Send a message to the OpenRouter API.

        Args:
            system_prompt: The system prompt to set context for the model.
            user_message: The user's message to send.
            model: The model identifier to use.

        Returns:
            ProviderResponse: The response from the model.

        Raises:
            RateLimitError: If the API returns a 429 rate limit error.
            httpx.HTTPStatusError: For other HTTP errors.
        """
        url = f"{self.base_url}/chat/completions"

        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }

        payload: dict[str, Any] = {
            "model": model,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_message},
            ],
        }

        start_time = time.perf_counter()

        async with httpx.AsyncClient() as client:
            response = await client.post(url, headers=headers, json=payload)

            latency_ms = (time.perf_counter() - start_time) * 1000

            # Handle rate limit errors
            if response.status_code == 429:
                retry_after = response.headers.get("Retry-After")
                retry_after_int = int(retry_after) if retry_after else None
                raise RateLimitError(
                    "Rate limit exceeded", retry_after=retry_after_int
                )

            # Raise for other HTTP errors
            response.raise_for_status()

            data = response.json()

            # Extract response content
            content = data["choices"][0]["message"]["content"]
            tokens_used = data.get("usage", {}).get("total_tokens", 0)

            return ProviderResponse(
                content=content,
                tokens_used=tokens_used,
                latency_ms=latency_ms,
            )
