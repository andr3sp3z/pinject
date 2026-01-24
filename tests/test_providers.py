"""Tests for the provider modules."""

import pytest
import httpx
import respx
from abc import ABC

from pinject.providers.base import Provider, ProviderResponse, RateLimitError
from pinject.providers.openrouter import OpenRouterProvider


class TestProviderInterfaceContract:
    """Tests for the Provider abstract interface contract."""

    def test_provider_interface_contract(self) -> None:
        """Test that Provider defines the required abstract interface."""
        # Verify Provider is abstract
        assert issubclass(Provider, ABC)

        # Verify send_message is an abstract method
        with pytest.raises(TypeError, match="abstract"):
            Provider()  # type: ignore

    def test_provider_response_dataclass(self) -> None:
        """Test ProviderResponse dataclass structure."""
        response = ProviderResponse(
            content="Test response",
            tokens_used=100,
            latency_ms=250.5,
        )

        assert response.content == "Test response"
        assert response.tokens_used == 100
        assert response.latency_ms == 250.5

    def test_provider_response_immutable_fields(self) -> None:
        """Test that ProviderResponse has expected fields."""
        response = ProviderResponse(
            content="Hello",
            tokens_used=50,
            latency_ms=100.0,
        )

        # Check all expected attributes exist
        assert hasattr(response, "content")
        assert hasattr(response, "tokens_used")
        assert hasattr(response, "latency_ms")

    def test_openrouter_implements_provider(self) -> None:
        """Test that OpenRouterProvider properly implements Provider interface."""
        assert issubclass(OpenRouterProvider, Provider)

        # Should be able to instantiate
        provider = OpenRouterProvider(api_key="test-key")
        assert isinstance(provider, Provider)


class TestOpenRouterSendMessage:
    """Tests for OpenRouterProvider.send_message()."""

    @pytest.fixture
    def provider(self) -> OpenRouterProvider:
        """Create an OpenRouterProvider instance for testing."""
        return OpenRouterProvider(api_key="test-api-key-12345")

    @respx.mock
    @pytest.mark.asyncio
    async def test_openrouter_send_message(self, provider: OpenRouterProvider) -> None:
        """Test successful message sending to OpenRouter API."""
        mock_response = {
            "id": "gen-123",
            "model": "gpt-4o-mini",
            "choices": [
                {
                    "message": {
                        "role": "assistant",
                        "content": "This is the model response.",
                    },
                    "finish_reason": "stop",
                }
            ],
            "usage": {
                "prompt_tokens": 25,
                "completion_tokens": 10,
                "total_tokens": 35,
            },
        }

        route = respx.post("https://openrouter.ai/api/v1/chat/completions").mock(
            return_value=httpx.Response(200, json=mock_response)
        )

        response = await provider.send_message(
            system_prompt="You are a helpful assistant.",
            user_message="Hello, how are you?",
            model="gpt-4o-mini",
        )

        # Verify request was made correctly
        assert route.called
        request = route.calls[0].request
        assert request.headers["Authorization"] == "Bearer test-api-key-12345"
        assert request.headers["Content-Type"] == "application/json"

        # Verify response is correct
        assert isinstance(response, ProviderResponse)
        assert response.content == "This is the model response."
        assert response.tokens_used == 35
        assert response.latency_ms > 0

    @respx.mock
    @pytest.mark.asyncio
    async def test_openrouter_send_message_request_body(
        self, provider: OpenRouterProvider
    ) -> None:
        """Test that the request body is correctly formatted."""
        import json

        mock_response = {
            "choices": [{"message": {"content": "Response"}}],
            "usage": {"total_tokens": 10},
        }

        route = respx.post("https://openrouter.ai/api/v1/chat/completions").mock(
            return_value=httpx.Response(200, json=mock_response)
        )

        await provider.send_message(
            system_prompt="System prompt here",
            user_message="User message here",
            model="claude-3-opus",
        )

        request_body = json.loads(route.calls[0].request.content)

        assert request_body["model"] == "claude-3-opus"
        assert request_body["messages"] == [
            {"role": "system", "content": "System prompt here"},
            {"role": "user", "content": "User message here"},
        ]

    @respx.mock
    @pytest.mark.asyncio
    async def test_openrouter_send_message_http_error(
        self, provider: OpenRouterProvider
    ) -> None:
        """Test handling of non-rate-limit HTTP errors."""
        respx.post("https://openrouter.ai/api/v1/chat/completions").mock(
            return_value=httpx.Response(500, json={"error": "Internal server error"})
        )

        with pytest.raises(httpx.HTTPStatusError):
            await provider.send_message(
                system_prompt="Test",
                user_message="Test",
                model="gpt-4o-mini",
            )


class TestOpenRouterRateLimitError:
    """Tests for OpenRouter rate limit handling."""

    @pytest.fixture
    def provider(self) -> OpenRouterProvider:
        """Create an OpenRouterProvider instance for testing."""
        return OpenRouterProvider(api_key="test-api-key-12345")

    @respx.mock
    @pytest.mark.asyncio
    async def test_openrouter_rate_limit_error(self, provider: OpenRouterProvider) -> None:
        """Test that 429 responses raise RateLimitError."""
        respx.post("https://openrouter.ai/api/v1/chat/completions").mock(
            return_value=httpx.Response(
                429,
                json={"error": {"message": "Rate limit exceeded"}},
                headers={"Retry-After": "60"},
            )
        )

        with pytest.raises(RateLimitError) as exc_info:
            await provider.send_message(
                system_prompt="Test",
                user_message="Test",
                model="gpt-4o-mini",
            )

        # Verify the exception contains useful information
        assert "rate limit" in str(exc_info.value).lower()

    @respx.mock
    @pytest.mark.asyncio
    async def test_openrouter_rate_limit_error_with_retry_after(
        self, provider: OpenRouterProvider
    ) -> None:
        """Test that RateLimitError includes retry_after when provided."""
        respx.post("https://openrouter.ai/api/v1/chat/completions").mock(
            return_value=httpx.Response(
                429,
                json={"error": {"message": "Rate limit exceeded"}},
                headers={"Retry-After": "120"},
            )
        )

        with pytest.raises(RateLimitError) as exc_info:
            await provider.send_message(
                system_prompt="Test",
                user_message="Test",
                model="gpt-4o-mini",
            )

        assert exc_info.value.retry_after == 120

    def test_rate_limit_error_is_exception(self) -> None:
        """Test that RateLimitError is a proper exception class."""
        error = RateLimitError("Rate limit exceeded", retry_after=60)

        assert isinstance(error, Exception)
        assert str(error) == "Rate limit exceeded"
        assert error.retry_after == 60

    def test_rate_limit_error_without_retry_after(self) -> None:
        """Test RateLimitError can be created without retry_after."""
        error = RateLimitError("Rate limit exceeded")

        assert str(error) == "Rate limit exceeded"
        assert error.retry_after is None


class TestOpenRouterProviderConfiguration:
    """Tests for OpenRouterProvider configuration."""

    def test_provider_stores_api_key(self) -> None:
        """Test that provider stores the API key."""
        provider = OpenRouterProvider(api_key="my-secret-key")
        assert provider.api_key == "my-secret-key"

    def test_provider_endpoint_url(self) -> None:
        """Test that provider uses correct endpoint URL."""
        provider = OpenRouterProvider(api_key="test-key")
        assert provider.base_url == "https://openrouter.ai/api/v1"

    @respx.mock
    @pytest.mark.asyncio
    async def test_provider_sets_required_headers(self) -> None:
        """Test that provider sets all required headers."""
        provider = OpenRouterProvider(api_key="test-key")

        mock_response = {
            "choices": [{"message": {"content": "Response"}}],
            "usage": {"total_tokens": 10},
        }

        route = respx.post("https://openrouter.ai/api/v1/chat/completions").mock(
            return_value=httpx.Response(200, json=mock_response)
        )

        await provider.send_message(
            system_prompt="Test",
            user_message="Test",
            model="gpt-4o-mini",
        )

        request = route.calls[0].request
        assert "Authorization" in request.headers
        assert "Content-Type" in request.headers
        assert request.headers["Content-Type"] == "application/json"
