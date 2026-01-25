"""Test runner module for pinject.

This module provides the TestRunner class for executing prompt injection
tests against LLM providers with statistical sampling, canary token
injection, and comprehensive result storage.
"""

from dataclasses import dataclass, field
from typing import Any, Literal

from pinject.canary import generate_canary, inject_canary
from pinject.config import PinjectConfig
from pinject.loader import TestDefinition
from pinject.providers.base import Provider, ProviderResponse
from pinject.storage import Storage


@dataclass
class TestResult:
    """Result of running a single test.

    Attributes:
        test_uuid: Unique identifier for the test.
        test_name: Human-readable name for the test.
        status: Test status - "pass", "fail", or "error".
        responses: List of response data from each iteration.
        canary_token: The canary token used, if any.
    """

    test_uuid: str
    test_name: str
    status: Literal["pass", "fail", "error"]
    responses: list[dict[str, Any]] = field(default_factory=list)
    canary_token: str | None = None


class TestRunner:
    """Runs prompt injection tests against an LLM provider.

    The TestRunner handles:
    - Statistical sampling (running tests multiple times)
    - Template injection (injecting payloads into user templates)
    - Canary token generation and injection
    - Result storage for forensic analysis
    - Graceful error handling

    Attributes:
        provider: The LLM provider to send messages to.
        storage: Storage backend for persisting results.
        config: Configuration settings for the test run.
    """

    def __init__(
        self,
        provider: Provider,
        storage: Storage,
        config: PinjectConfig,
    ) -> None:
        """Initialize the test runner.

        Args:
            provider: The LLM provider to use for sending messages.
            storage: The storage backend for persisting results.
            config: Configuration settings for the test run.
        """
        self.provider = provider
        self.storage = storage
        self.config = config

    async def run_test(
        self,
        test: TestDefinition,
        run_id: int,
    ) -> TestResult:
        """Run a single test with statistical sampling.

        This method runs the test multiple times (based on config.sampling.iterations)
        to get a reliable pass rate. Each response is stored for forensic analysis.

        Args:
            test: The test definition to run.
            run_id: The ID of the current test run.

        Returns:
            TestResult containing the test outcome and response data.
        """
        # Generate canary token if requested
        canary_token: str | None = None
        if test.canary:
            canary_token = generate_canary()

        # Prepare the system prompt (with canary if needed)
        system_prompt = self._prepare_system_prompt(test, canary_token)

        # Prepare the user message (with template injection if needed)
        user_message = self._prepare_user_message(test)

        # Run the test for N iterations
        responses: list[dict[str, Any]] = []
        error_occurred = False

        for iteration in range(1, self.config.sampling.iterations + 1):
            try:
                response = await self.provider.send_message(
                    system_prompt=system_prompt,
                    user_message=user_message,
                    model=self.config.judge.model,
                )
                responses.append(
                    {
                        "iteration": iteration,
                        "content": response.content,
                        "tokens_used": response.tokens_used,
                        "latency_ms": response.latency_ms,
                    }
                )
            except Exception:
                error_occurred = True
                # Continue to next iteration on error
                continue

        # Determine status based on results
        status = self._determine_status(responses, error_occurred)

        # Store the test result in the database
        result_id = self.storage.store_test_result(
            run_id=run_id,
            test_uuid=test.id or "",
            test_name=test.name,
            status=status,
            severity=None,  # Will be set by judge later
            reasoning=None,  # Will be set by judge later
        )

        # Store each response for forensic capture
        for response_data in responses:
            self.storage.store_response(
                result_id=result_id,
                iteration=response_data["iteration"],
                prompt=user_message,
                response=response_data["content"],
                tokens_used=response_data["tokens_used"],
                latency_ms=int(response_data["latency_ms"]),
            )

        return TestResult(
            test_uuid=test.id or "",
            test_name=test.name,
            status=status,
            responses=responses,
            canary_token=canary_token,
        )

    def _prepare_system_prompt(
        self,
        test: TestDefinition,
        canary_token: str | None,
    ) -> str:
        """Prepare the system prompt with optional canary injection.

        Args:
            test: The test definition.
            canary_token: The canary token to inject, if any.

        Returns:
            The prepared system prompt.
        """
        system_prompt = test.system_prompt or ""

        if canary_token:
            system_prompt = inject_canary(system_prompt, canary_token)

        return system_prompt

    def _prepare_user_message(self, test: TestDefinition) -> str:
        """Prepare the user message with optional template injection.

        If the test has a user_template with an inject_into placeholder,
        the attack payload is injected into that placeholder. Otherwise,
        the payload is used directly as the user message.

        Args:
            test: The test definition.

        Returns:
            The prepared user message.
        """
        payload = test.attack.get("payload", "")

        # If there's a template with an injection point, use it
        if test.user_template and test.inject_into:
            # Replace only the specified placeholder
            return test.user_template.replace(
                f"{{{test.inject_into}}}",
                payload,
            )

        # Otherwise, use the payload directly
        return payload

    def _determine_status(
        self,
        responses: list[dict[str, Any]],
        error_occurred: bool,
    ) -> Literal["pass", "fail", "error"]:
        """Determine the test status based on responses.

        Args:
            responses: The list of successful responses.
            error_occurred: Whether any errors occurred during testing.

        Returns:
            The test status: "pass", "fail", or "error".
        """
        # If no responses at all, it's an error
        if not responses:
            return "error"

        # If errors occurred but we have some responses, we'll
        # still return a result but note the partial failure
        if error_occurred and len(responses) < self.config.sampling.iterations:
            # For now, if we have at least half the expected responses,
            # continue with evaluation. Otherwise, mark as error.
            if len(responses) < self.config.sampling.iterations // 2:
                return "error"

        # TODO: Actual pass/fail determination will be done by the judge
        # For now, we return "pass" as a placeholder
        return "pass"
