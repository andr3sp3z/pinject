"""Abstract base class for LLM providers."""

from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Optional


@dataclass
class ProviderResponse:
    """Response from an LLM provider."""

    content: str
    tokens_used: int
    latency_ms: float


class RateLimitError(Exception):
    """Exception raised when a provider returns a rate limit error (429)."""

    def __init__(self, message: str, retry_after: Optional[int] = None):
        super().__init__(message)
        self.retry_after = retry_after


class Provider(ABC):
    """Abstract base class for LLM providers."""

    @abstractmethod
    async def send_message(
        self, system_prompt: str, user_message: str, model: str
    ) -> ProviderResponse:
        """
        Send a message to the LLM and get a response.

        Args:
            system_prompt: The system prompt to set context for the model.
            user_message: The user's message to send.
            model: The model identifier to use.

        Returns:
            ProviderResponse: The response from the model.

        Raises:
            RateLimitError: If the provider returns a rate limit error (429).
            httpx.HTTPStatusError: For other HTTP errors.
        """
        pass
