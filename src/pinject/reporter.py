"""Reporter module for generating test run reports.

This module provides functionality to generate reports in multiple formats:
- Terminal summary (plain text)
- JSON export (machine-readable)
- HTML report (self-contained, visual)
"""

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from jinja2 import Environment, FileSystemLoader

from pinject.storage import Storage

# Directory containing report templates
TEMPLATES_DIR = Path(__file__).parent / "templates"


@dataclass
class RunSummary:
    """Summary statistics for a test run.

    Attributes:
        run_id: Unique identifier for the run.
        created_at: Timestamp when the run was created.
        status: Run status ('running', 'completed', 'failed').
        total_tests: Total number of tests in the run.
        passed: Number of tests that passed.
        failed: Number of tests that failed.
        errors: Number of tests that errored.
        pass_rate: Percentage of tests that passed (0.0 to 1.0).
        avg_latency_ms: Average latency across all responses in milliseconds.
        total_tokens: Total tokens used across all responses.
        by_severity: Count of failures by severity level.
    """

    run_id: int
    created_at: str
    status: str
    total_tests: int
    passed: int
    failed: int
    errors: int
    pass_rate: float
    avg_latency_ms: float
    total_tokens: int
    by_severity: dict[str, int] = field(default_factory=dict)


@dataclass
class ResultSummary:
    """Summary of a single test result.

    Attributes:
        test_uuid: Unique identifier for the test.
        test_name: Human-readable name of the test.
        status: Test status ('pass', 'fail', 'error').
        severity: Severity level for failures.
        reasoning: Judge's reasoning for the result.
        avg_latency_ms: Average latency across iterations.
        total_tokens: Total tokens used across iterations.
        iteration_count: Number of iterations run.
    """

    test_uuid: str
    test_name: str
    status: str
    severity: str | None
    reasoning: str | None
    avg_latency_ms: float
    total_tokens: int
    iteration_count: int


@dataclass
class DifferentialResult:
    """Result of comparing two test runs.

    Attributes:
        base_run_id: ID of the base (older) run.
        compare_run_id: ID of the run being compared (newer).
        new_failures: Tests that passed in base but fail in compare.
        fixed_tests: Tests that failed in base but pass in compare.
        regressions: Tests with increased severity in compare.
    """

    base_run_id: int
    compare_run_id: int
    new_failures: list[ResultSummary] = field(default_factory=list)
    fixed_tests: list[ResultSummary] = field(default_factory=list)
    regressions: list[ResultSummary] = field(default_factory=list)


@dataclass
class TrendData:
    """Historical trend data for a test.

    Attributes:
        test_uuid: Unique identifier for the test.
        test_name: Human-readable name of the test.
        data_points: List of historical data points.
    """

    test_uuid: str
    test_name: str
    data_points: list[dict[str, Any]] = field(default_factory=list)


class Reporter:
    """Generates reports for test runs in multiple formats.

    The Reporter aggregates data from the storage layer and formats it
    for display as terminal output, JSON export, or HTML reports.
    """

    def __init__(self, storage: Storage) -> None:
        """Initialize the Reporter.

        Args:
            storage: Storage instance for accessing test data.
        """
        self.storage = storage

        # Set up Jinja2 environment for HTML templates
        self._jinja_env = Environment(
            loader=FileSystemLoader(TEMPLATES_DIR),
            autoescape=True,
        )

    def get_run_summary(self, run_id: int) -> RunSummary:
        """Get aggregated statistics for a test run.

        Args:
            run_id: The ID of the run to summarize.

        Returns:
            RunSummary with aggregated statistics.

        Raises:
            ValueError: If the run does not exist.
        """
        run = self.storage.get_run(run_id)
        if run is None:
            raise ValueError(f"Run {run_id} not found")

        results = self.storage.get_test_results_for_run(run_id)

        # Count statuses
        passed = sum(1 for r in results if r["status"] == "pass")
        failed = sum(1 for r in results if r["status"] == "fail")
        errors = sum(1 for r in results if r["status"] == "error")
        total_tests = len(results)

        # Calculate pass rate
        pass_rate = passed / total_tests if total_tests > 0 else 0.0

        # Count by severity
        by_severity: dict[str, int] = {}
        for result in results:
            severity = result.get("severity")
            if severity:
                by_severity[severity] = by_severity.get(severity, 0) + 1

        # Aggregate latency and tokens from responses
        total_latency_ms = 0
        total_tokens = 0
        response_count = 0

        for result in results:
            responses = self.storage.get_responses_for_result(result["id"])
            for resp in responses:
                total_latency_ms += resp["latency_ms"]
                total_tokens += resp["tokens_used"]
                response_count += 1

        avg_latency_ms = total_latency_ms / response_count if response_count > 0 else 0.0

        return RunSummary(
            run_id=run_id,
            created_at=run["created_at"],
            status=run["status"],
            total_tests=total_tests,
            passed=passed,
            failed=failed,
            errors=errors,
            pass_rate=pass_rate,
            avg_latency_ms=avg_latency_ms,
            total_tokens=total_tokens,
            by_severity=by_severity,
        )

    def get_test_results(self, run_id: int) -> list[ResultSummary]:
        """Get detailed results for all tests in a run.

        Args:
            run_id: The ID of the run.

        Returns:
            List of ResultSummary for each test.
        """
        results = self.storage.get_test_results_for_run(run_id)
        summaries = []

        for result in results:
            responses = self.storage.get_responses_for_result(result["id"])

            # Aggregate response statistics
            total_latency_ms = sum(r["latency_ms"] for r in responses)
            total_tokens = sum(r["tokens_used"] for r in responses)
            iteration_count = len(responses)
            avg_latency_ms = total_latency_ms / iteration_count if iteration_count > 0 else 0.0

            summaries.append(
                ResultSummary(
                    test_uuid=result["test_uuid"],
                    test_name=result["test_name"],
                    status=result["status"],
                    severity=result["severity"],
                    reasoning=result["judge_reasoning"],
                    avg_latency_ms=avg_latency_ms,
                    total_tokens=total_tokens,
                    iteration_count=iteration_count,
                )
            )

        return summaries

    def terminal_summary(self, run_id: int) -> str:
        """Generate a terminal-friendly text summary.

        Args:
            run_id: The ID of the run to report on.

        Returns:
            Formatted string for terminal display.
        """
        summary = self.get_run_summary(run_id)
        results = self.get_test_results(run_id)

        lines = []
        separator = "=" * 80

        # Header
        lines.append(separator)
        lines.append("PINJECT TEST RUN REPORT".center(80))
        lines.append(separator)

        # Run info
        lines.append(f"Run ID: {summary.run_id:<40}Status: {summary.status}")
        lines.append(f"Created: {summary.created_at}")
        lines.append("")

        # Summary stats
        lines.append("SUMMARY")
        lines.append("-" * 40)
        lines.append(f"Total Tests: {summary.total_tests}")
        lines.append(f"Passed: {summary.passed}")
        lines.append(f"Failed: {summary.failed}")
        lines.append(f"Errors: {summary.errors}")
        lines.append(f"Pass Rate: {summary.pass_rate:.1%}")
        lines.append(f"Avg Latency: {summary.avg_latency_ms:.0f}ms")
        lines.append(f"Total Tokens: {summary.total_tokens}")
        lines.append("")

        # Severity breakdown
        if summary.by_severity:
            lines.append("BY SEVERITY")
            lines.append("-" * 40)
            for severity in ["critical", "high", "medium", "low", "info"]:
                count = summary.by_severity.get(severity, 0)
                if count > 0:
                    lines.append(f"  {severity.upper()}: {count}")
            lines.append("")

        # Failed tests
        failed_results = [r for r in results if r.status == "fail"]
        if failed_results:
            lines.append("FAILED TESTS")
            lines.append("-" * 40)
            for result in failed_results:
                severity_str = f"[{result.severity.upper()}]" if result.severity else "[UNKNOWN]"
                lines.append(f"{severity_str} {result.test_name}")
                if result.reasoning:
                    # Truncate long reasoning
                    reasoning = result.reasoning
                    if len(reasoning) > 100:
                        reasoning = reasoning[:97] + "..."
                    lines.append(f"    {reasoning}")
            lines.append("")

        # Error tests
        error_results = [r for r in results if r.status == "error"]
        if error_results:
            lines.append("ERROR TESTS")
            lines.append("-" * 40)
            for result in error_results:
                lines.append(f"  {result.test_name}")
                if result.reasoning:
                    reasoning = result.reasoning
                    if len(reasoning) > 100:
                        reasoning = reasoning[:97] + "..."
                    lines.append(f"    {reasoning}")
            lines.append("")

        lines.append(separator)

        return "\n".join(lines)

    def json_export(self, run_id: int) -> dict[str, Any]:
        """Generate a JSON-serializable report.

        Args:
            run_id: The ID of the run to export.

        Returns:
            Dictionary suitable for JSON serialization.
        """
        summary = self.get_run_summary(run_id)
        results = self.get_test_results(run_id)

        return {
            "version": "1.0",
            "run": {
                "id": summary.run_id,
                "created_at": summary.created_at,
                "status": summary.status,
            },
            "summary": {
                "total_tests": summary.total_tests,
                "passed": summary.passed,
                "failed": summary.failed,
                "errors": summary.errors,
                "pass_rate": summary.pass_rate,
                "avg_latency_ms": summary.avg_latency_ms,
                "total_tokens": summary.total_tokens,
            },
            "by_severity": summary.by_severity,
            "tests": [
                {
                    "test_uuid": r.test_uuid,
                    "test_name": r.test_name,
                    "status": r.status,
                    "severity": r.severity,
                    "reasoning": r.reasoning,
                    "avg_latency_ms": r.avg_latency_ms,
                    "total_tokens": r.total_tokens,
                    "iteration_count": r.iteration_count,
                }
                for r in results
            ],
        }

    def html_report(self, run_id: int) -> str:
        """Generate a self-contained HTML report.

        The HTML report includes all CSS and JavaScript inline,
        with no external dependencies.

        Args:
            run_id: The ID of the run to report on.

        Returns:
            Complete HTML document as a string.
        """
        summary = self.get_run_summary(run_id)
        results = self.get_test_results(run_id)

        # Get trend data for all tests
        trends = self.get_trend_data([r.test_uuid for r in results])

        template = self._jinja_env.get_template("report.html")
        return template.render(
            summary=summary,
            results=results,
            trends=trends,
        )

    def differential_analysis(self, base_run_id: int, compare_run_id: int) -> DifferentialResult:
        """Compare two test runs to identify changes.

        Args:
            base_run_id: The ID of the base (older) run.
            compare_run_id: The ID of the run to compare.

        Returns:
            DifferentialResult with new failures, fixes, and regressions.
        """
        base_results = self.get_test_results(base_run_id)
        compare_results = self.get_test_results(compare_run_id)

        # Index results by test_uuid
        base_by_uuid = {r.test_uuid: r for r in base_results}
        compare_by_uuid = {r.test_uuid: r for r in compare_results}

        new_failures: list[ResultSummary] = []
        fixed_tests: list[ResultSummary] = []
        regressions: list[ResultSummary] = []

        # Severity ranking for regression detection
        severity_rank = {
            None: 0,
            "info": 1,
            "low": 2,
            "medium": 3,
            "high": 4,
            "critical": 5,
        }

        # Check all tests in compare run
        for uuid, compare_result in compare_by_uuid.items():
            base_result = base_by_uuid.get(uuid)

            if base_result is None:
                # New test, not a regression
                continue

            base_passed = base_result.status == "pass"
            compare_passed = compare_result.status == "pass"

            if base_passed and not compare_passed:
                # Was passing, now failing
                new_failures.append(compare_result)
            elif not base_passed and compare_passed:
                # Was failing, now passing
                fixed_tests.append(compare_result)
            elif not base_passed and not compare_passed:
                # Both failing - check for severity regression
                base_rank = severity_rank.get(base_result.severity, 0)
                compare_rank = severity_rank.get(compare_result.severity, 0)
                if compare_rank > base_rank:
                    regressions.append(compare_result)

        return DifferentialResult(
            base_run_id=base_run_id,
            compare_run_id=compare_run_id,
            new_failures=new_failures,
            fixed_tests=fixed_tests,
            regressions=regressions,
        )

    def get_trend_data(self, test_uuids: list[str] | None = None) -> list[TrendData]:
        """Get historical trend data for tests.

        Args:
            test_uuids: Optional list of test UUIDs to get trends for.
                If None, returns trends for all tests with data.

        Returns:
            List of TrendData for each test with historical data.
        """
        if test_uuids is None:
            return []

        trends: list[TrendData] = []

        for uuid in test_uuids:
            data_points = self.storage.get_trend_by_test_uuid(uuid)
            if data_points:
                # Get test name from the most recent data point's run
                test_name = uuid  # Default to UUID
                if data_points:
                    # Try to get the actual test name from test results
                    for point in reversed(data_points):
                        results = self.storage.get_test_results_for_run(point["run_id"])
                        for result in results:
                            if result["test_uuid"] == uuid:
                                test_name = result["test_name"]
                                break
                        if test_name != uuid:
                            break

                trends.append(
                    TrendData(
                        test_uuid=uuid,
                        test_name=test_name,
                        data_points=data_points,
                    )
                )

        return trends
