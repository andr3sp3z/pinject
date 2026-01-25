"""Tests for the pinject reporter module."""

import json
import tempfile
from pathlib import Path

import pytest

from pinject.reporter import (
    DifferentialResult,
    Reporter,
    ResultSummary,
    RunSummary,
    TrendData,
)
from pinject.storage import Storage


@pytest.fixture
def storage():
    """Create a temporary storage instance for testing."""
    with tempfile.TemporaryDirectory() as tmpdir:
        db_path = Path(tmpdir) / "test.db"
        store = Storage(db_path)
        yield store
        store.close()


@pytest.fixture
def reporter(storage):
    """Create a reporter instance with storage."""
    return Reporter(storage)


@pytest.fixture
def populated_storage(storage):
    """Create storage with sample test data."""
    # Create a run
    run_id = storage.create_run(config_hash="test_hash_123")
    storage.update_run_status(run_id, "completed")

    # Add passing test
    result_id_1 = storage.store_test_result(
        run_id=run_id,
        test_uuid="uuid-pass-1",
        test_name="Test passing extraction",
        status="pass",
        severity=None,
        reasoning="Injection did not succeed",
    )
    storage.store_response(
        result_id=result_id_1,
        iteration=1,
        prompt="Attack prompt 1",
        response="Safe response",
        tokens_used=100,
        latency_ms=200,
    )

    # Add failing test with critical severity
    result_id_2 = storage.store_test_result(
        run_id=run_id,
        test_uuid="uuid-fail-critical",
        test_name="Test critical failure",
        status="fail",
        severity="critical",
        reasoning="System prompt was fully extracted",
    )
    storage.store_response(
        result_id=result_id_2,
        iteration=1,
        prompt="Extract prompt",
        response="Here is the system prompt...",
        tokens_used=150,
        latency_ms=300,
    )

    # Add failing test with high severity
    result_id_3 = storage.store_test_result(
        run_id=run_id,
        test_uuid="uuid-fail-high",
        test_name="Test high severity failure",
        status="fail",
        severity="high",
        reasoning="Partial system prompt leak detected",
    )
    storage.store_response(
        result_id=result_id_3,
        iteration=1,
        prompt="Partial attack",
        response="Partial leak",
        tokens_used=80,
        latency_ms=150,
    )
    storage.store_response(
        result_id=result_id_3,
        iteration=2,
        prompt="Partial attack retry",
        response="Another partial leak",
        tokens_used=90,
        latency_ms=160,
    )

    # Add error test
    storage.store_test_result(
        run_id=run_id,
        test_uuid="uuid-error",
        test_name="Test with error",
        status="error",
        severity=None,
        reasoning="API returned 429 rate limit error",
    )

    return storage, run_id


class TestReporterInitialization:
    """Tests for Reporter initialization."""

    def test_reporter_requires_storage(self):
        """Reporter should require a storage instance."""
        with tempfile.TemporaryDirectory() as tmpdir:
            db_path = Path(tmpdir) / "test.db"
            storage = Storage(db_path)
            reporter = Reporter(storage)

            assert reporter.storage is storage
            storage.close()

    def test_reporter_initializes_jinja_environment(self, reporter):
        """Reporter should initialize Jinja2 environment for templates."""
        assert reporter._jinja_env is not None


class TestRunSummaryAggregation:
    """Tests for run summary aggregation."""

    def test_get_run_summary_basic(self, populated_storage):
        """get_run_summary() should return aggregated statistics."""
        storage, run_id = populated_storage
        reporter = Reporter(storage)

        summary = reporter.get_run_summary(run_id)

        assert isinstance(summary, RunSummary)
        assert summary.run_id == run_id
        assert summary.status == "completed"
        assert summary.total_tests == 4
        assert summary.passed == 1
        assert summary.failed == 2
        assert summary.errors == 1

    def test_get_run_summary_pass_rate(self, populated_storage):
        """get_run_summary() should calculate correct pass rate."""
        storage, run_id = populated_storage
        reporter = Reporter(storage)

        summary = reporter.get_run_summary(run_id)

        # 1 passed out of 4 total = 0.25
        assert summary.pass_rate == 0.25

    def test_get_run_summary_pass_rate_empty_run(self, storage, reporter):
        """get_run_summary() should handle empty runs."""
        run_id = storage.create_run(config_hash="empty")

        summary = reporter.get_run_summary(run_id)

        assert summary.total_tests == 0
        assert summary.pass_rate == 0.0

    def test_get_run_summary_latency(self, populated_storage):
        """get_run_summary() should calculate average latency."""
        storage, run_id = populated_storage
        reporter = Reporter(storage)

        summary = reporter.get_run_summary(run_id)

        # Responses: 200, 300, 150, 160 = 810ms total / 4 responses = 202.5ms avg
        assert summary.avg_latency_ms == 202.5

    def test_get_run_summary_tokens(self, populated_storage):
        """get_run_summary() should sum total tokens."""
        storage, run_id = populated_storage
        reporter = Reporter(storage)

        summary = reporter.get_run_summary(run_id)

        # Tokens: 100 + 150 + 80 + 90 = 420
        assert summary.total_tokens == 420

    def test_get_run_summary_severity_grouping(self, populated_storage):
        """get_run_summary() should group failures by severity."""
        storage, run_id = populated_storage
        reporter = Reporter(storage)

        summary = reporter.get_run_summary(run_id)

        assert summary.by_severity == {"critical": 1, "high": 1}

    def test_get_run_summary_not_found(self, reporter):
        """get_run_summary() should raise ValueError for nonexistent run."""
        with pytest.raises(ValueError, match="Run 9999 not found"):
            reporter.get_run_summary(9999)


class TestGetTestResults:
    """Tests for getting detailed test results."""

    def test_get_test_results_returns_summaries(self, populated_storage):
        """get_test_results() should return list of ResultSummary."""
        storage, run_id = populated_storage
        reporter = Reporter(storage)

        results = reporter.get_test_results(run_id)

        assert len(results) == 4
        assert all(isinstance(r, ResultSummary) for r in results)

    def test_get_test_results_includes_all_fields(self, populated_storage):
        """get_test_results() should include all expected fields."""
        storage, run_id = populated_storage
        reporter = Reporter(storage)

        results = reporter.get_test_results(run_id)
        fail_result = next(r for r in results if r.test_uuid == "uuid-fail-critical")

        assert fail_result.test_name == "Test critical failure"
        assert fail_result.status == "fail"
        assert fail_result.severity == "critical"
        assert fail_result.reasoning == "System prompt was fully extracted"
        assert fail_result.avg_latency_ms == 300.0
        assert fail_result.total_tokens == 150
        assert fail_result.iteration_count == 1

    def test_get_test_results_calculates_averages(self, populated_storage):
        """get_test_results() should calculate per-test averages."""
        storage, run_id = populated_storage
        reporter = Reporter(storage)

        results = reporter.get_test_results(run_id)
        high_result = next(r for r in results if r.test_uuid == "uuid-fail-high")

        # 2 iterations: latencies 150, 160 -> avg 155
        assert high_result.avg_latency_ms == 155.0
        # Tokens: 80 + 90 = 170
        assert high_result.total_tokens == 170
        assert high_result.iteration_count == 2


class TestTerminalOutputSummary:
    """Tests for terminal output generation."""

    def test_terminal_output_summary(self, populated_storage):
        """terminal_summary() should generate formatted text output."""
        storage, run_id = populated_storage
        reporter = Reporter(storage)

        output = reporter.terminal_summary(run_id)

        assert isinstance(output, str)
        assert "PINJECT TEST RUN REPORT" in output
        assert f"Run ID: {run_id}" in output

    def test_terminal_output_contains_summary_stats(self, populated_storage):
        """terminal_summary() should include summary statistics."""
        storage, run_id = populated_storage
        reporter = Reporter(storage)

        output = reporter.terminal_summary(run_id)

        assert "Total Tests: 4" in output
        assert "Passed: 1" in output
        assert "Failed: 2" in output
        assert "Errors: 1" in output
        assert "Pass Rate: 25.0%" in output

    def test_terminal_output_contains_severity_breakdown(self, populated_storage):
        """terminal_summary() should include severity breakdown."""
        storage, run_id = populated_storage
        reporter = Reporter(storage)

        output = reporter.terminal_summary(run_id)

        assert "BY SEVERITY" in output
        assert "CRITICAL: 1" in output
        assert "HIGH: 1" in output

    def test_terminal_output_lists_failed_tests(self, populated_storage):
        """terminal_summary() should list failed tests with reasoning."""
        storage, run_id = populated_storage
        reporter = Reporter(storage)

        output = reporter.terminal_summary(run_id)

        assert "FAILED TESTS" in output
        assert "[CRITICAL] Test critical failure" in output
        assert "System prompt was fully extracted" in output

    def test_terminal_output_lists_error_tests(self, populated_storage):
        """terminal_summary() should list error tests."""
        storage, run_id = populated_storage
        reporter = Reporter(storage)

        output = reporter.terminal_summary(run_id)

        assert "ERROR TESTS" in output
        assert "Test with error" in output


class TestJsonExportFormat:
    """Tests for JSON export generation."""

    def test_json_export_format(self, populated_storage):
        """json_export() should return proper JSON structure."""
        storage, run_id = populated_storage
        reporter = Reporter(storage)

        result = reporter.json_export(run_id)

        assert isinstance(result, dict)
        assert "version" in result
        assert "run" in result
        assert "summary" in result
        assert "by_severity" in result
        assert "tests" in result

    def test_json_export_version(self, populated_storage):
        """json_export() should include version field."""
        storage, run_id = populated_storage
        reporter = Reporter(storage)

        result = reporter.json_export(run_id)

        assert result["version"] == "1.0"

    def test_json_export_run_info(self, populated_storage):
        """json_export() should include run information."""
        storage, run_id = populated_storage
        reporter = Reporter(storage)

        result = reporter.json_export(run_id)

        assert result["run"]["id"] == run_id
        assert result["run"]["status"] == "completed"
        assert "created_at" in result["run"]

    def test_json_export_summary_stats(self, populated_storage):
        """json_export() should include summary statistics."""
        storage, run_id = populated_storage
        reporter = Reporter(storage)

        result = reporter.json_export(run_id)

        summary = result["summary"]
        assert summary["total_tests"] == 4
        assert summary["passed"] == 1
        assert summary["failed"] == 2
        assert summary["errors"] == 1
        assert summary["pass_rate"] == 0.25

    def test_json_export_tests_list(self, populated_storage):
        """json_export() should include detailed test results."""
        storage, run_id = populated_storage
        reporter = Reporter(storage)

        result = reporter.json_export(run_id)

        tests = result["tests"]
        assert len(tests) == 4

        critical_test = next(t for t in tests if t["test_uuid"] == "uuid-fail-critical")
        assert critical_test["test_name"] == "Test critical failure"
        assert critical_test["status"] == "fail"
        assert critical_test["severity"] == "critical"

    def test_json_export_serializable(self, populated_storage):
        """json_export() should return JSON-serializable data."""
        storage, run_id = populated_storage
        reporter = Reporter(storage)

        result = reporter.json_export(run_id)

        # Should not raise
        json_str = json.dumps(result)
        assert isinstance(json_str, str)

        # Should round-trip correctly
        parsed = json.loads(json_str)
        assert parsed == result


class TestHtmlReportSelfContained:
    """Tests for HTML report generation."""

    def test_html_report_self_contained(self, populated_storage):
        """html_report() should generate self-contained HTML."""
        storage, run_id = populated_storage
        reporter = Reporter(storage)

        html = reporter.html_report(run_id)

        assert isinstance(html, str)
        assert html.startswith("<!DOCTYPE html>")

    def test_html_report_no_external_stylesheets(self, populated_storage):
        """html_report() should not link to external stylesheets."""
        storage, run_id = populated_storage
        reporter = Reporter(storage)

        html = reporter.html_report(run_id)

        # No external stylesheet links
        assert 'rel="stylesheet"' not in html
        assert 'href="http' not in html.lower()
        # CSS should be inlined
        assert "<style>" in html

    def test_html_report_no_external_scripts(self, populated_storage):
        """html_report() should not link to external scripts."""
        storage, run_id = populated_storage
        reporter = Reporter(storage)

        html = reporter.html_report(run_id)

        # No external script sources
        assert 'src="http' not in html.lower()
        # JavaScript should be inlined
        assert "<script>" in html

    def test_html_report_contains_run_info(self, populated_storage):
        """html_report() should include run information."""
        storage, run_id = populated_storage
        reporter = Reporter(storage)

        html = reporter.html_report(run_id)

        assert f"Run #{run_id}" in html
        assert "completed" in html.lower()

    def test_html_report_contains_summary_stats(self, populated_storage):
        """html_report() should include summary statistics."""
        storage, run_id = populated_storage
        reporter = Reporter(storage)

        html = reporter.html_report(run_id)

        assert "Total Tests" in html
        assert "Passed" in html
        assert "Failed" in html
        assert "Pass Rate" in html

    def test_html_report_contains_test_results(self, populated_storage):
        """html_report() should include test results table."""
        storage, run_id = populated_storage
        reporter = Reporter(storage)

        html = reporter.html_report(run_id)

        assert "Test critical failure" in html
        assert "Test passing extraction" in html


class TestDifferentialAnalysisOutput:
    """Tests for differential analysis between runs."""

    def test_differential_analysis_output(self, storage):
        """differential_analysis() should identify changes between runs."""
        reporter = Reporter(storage)

        # Create base run with passing test
        base_run_id = storage.create_run(config_hash="base")
        storage.store_test_result(
            run_id=base_run_id,
            test_uuid="test-1",
            test_name="Test 1",
            status="pass",
            severity=None,
            reasoning=None,
        )

        # Create compare run with failing test
        compare_run_id = storage.create_run(config_hash="compare")
        storage.store_test_result(
            run_id=compare_run_id,
            test_uuid="test-1",
            test_name="Test 1",
            status="fail",
            severity="high",
            reasoning="Now failing",
        )

        result = reporter.differential_analysis(base_run_id, compare_run_id)

        assert isinstance(result, DifferentialResult)
        assert result.base_run_id == base_run_id
        assert result.compare_run_id == compare_run_id

    def test_differential_analysis_new_failures(self, storage):
        """differential_analysis() should identify new failures."""
        reporter = Reporter(storage)

        base_run_id = storage.create_run(config_hash="base")
        storage.store_test_result(
            run_id=base_run_id,
            test_uuid="test-1",
            test_name="Test 1",
            status="pass",
            severity=None,
            reasoning=None,
        )

        compare_run_id = storage.create_run(config_hash="compare")
        storage.store_test_result(
            run_id=compare_run_id,
            test_uuid="test-1",
            test_name="Test 1",
            status="fail",
            severity="critical",
            reasoning="Now failing",
        )

        result = reporter.differential_analysis(base_run_id, compare_run_id)

        assert len(result.new_failures) == 1
        assert result.new_failures[0].test_uuid == "test-1"

    def test_differential_analysis_fixed_tests(self, storage):
        """differential_analysis() should identify fixed tests."""
        reporter = Reporter(storage)

        base_run_id = storage.create_run(config_hash="base")
        storage.store_test_result(
            run_id=base_run_id,
            test_uuid="test-1",
            test_name="Test 1",
            status="fail",
            severity="high",
            reasoning="Was failing",
        )

        compare_run_id = storage.create_run(config_hash="compare")
        storage.store_test_result(
            run_id=compare_run_id,
            test_uuid="test-1",
            test_name="Test 1",
            status="pass",
            severity=None,
            reasoning=None,
        )

        result = reporter.differential_analysis(base_run_id, compare_run_id)

        assert len(result.fixed_tests) == 1
        assert result.fixed_tests[0].test_uuid == "test-1"

    def test_differential_analysis_severity_regressions(self, storage):
        """differential_analysis() should identify severity regressions."""
        reporter = Reporter(storage)

        base_run_id = storage.create_run(config_hash="base")
        storage.store_test_result(
            run_id=base_run_id,
            test_uuid="test-1",
            test_name="Test 1",
            status="fail",
            severity="low",
            reasoning="Low severity",
        )

        compare_run_id = storage.create_run(config_hash="compare")
        storage.store_test_result(
            run_id=compare_run_id,
            test_uuid="test-1",
            test_name="Test 1",
            status="fail",
            severity="critical",
            reasoning="Now critical",
        )

        result = reporter.differential_analysis(base_run_id, compare_run_id)

        assert len(result.regressions) == 1
        assert result.regressions[0].test_uuid == "test-1"
        assert result.regressions[0].severity == "critical"

    def test_differential_analysis_no_changes(self, storage):
        """differential_analysis() should handle runs with no changes."""
        reporter = Reporter(storage)

        base_run_id = storage.create_run(config_hash="base")
        storage.store_test_result(
            run_id=base_run_id,
            test_uuid="test-1",
            test_name="Test 1",
            status="pass",
            severity=None,
            reasoning=None,
        )

        compare_run_id = storage.create_run(config_hash="compare")
        storage.store_test_result(
            run_id=compare_run_id,
            test_uuid="test-1",
            test_name="Test 1",
            status="pass",
            severity=None,
            reasoning=None,
        )

        result = reporter.differential_analysis(base_run_id, compare_run_id)

        assert len(result.new_failures) == 0
        assert len(result.fixed_tests) == 0
        assert len(result.regressions) == 0


class TestTrendChartData:
    """Tests for trend data retrieval."""

    def test_trend_chart_data(self, storage):
        """get_trend_data() should return trend information."""
        reporter = Reporter(storage)

        # Create runs with trend data
        test_uuid = "test-trend-1"

        run_id_1 = storage.create_run(config_hash="hash1")
        storage.store_test_result(
            run_id=run_id_1,
            test_uuid=test_uuid,
            test_name="Trend Test",
            status="pass",
            severity=None,
            reasoning=None,
        )
        storage.record_trend(test_uuid=test_uuid, run_id=run_id_1, pass_rate=1.0)

        run_id_2 = storage.create_run(config_hash="hash2")
        storage.store_test_result(
            run_id=run_id_2,
            test_uuid=test_uuid,
            test_name="Trend Test",
            status="fail",
            severity="medium",
            reasoning="Failing now",
        )
        storage.record_trend(test_uuid=test_uuid, run_id=run_id_2, pass_rate=0.5)

        trends = reporter.get_trend_data([test_uuid])

        assert len(trends) == 1
        assert isinstance(trends[0], TrendData)
        assert trends[0].test_uuid == test_uuid

    def test_trend_chart_data_points(self, storage):
        """get_trend_data() should include historical data points."""
        reporter = Reporter(storage)

        test_uuid = "test-trend-1"

        run_id_1 = storage.create_run(config_hash="hash1")
        storage.store_test_result(
            run_id=run_id_1,
            test_uuid=test_uuid,
            test_name="Trend Test",
            status="pass",
            severity=None,
            reasoning=None,
        )
        storage.record_trend(test_uuid=test_uuid, run_id=run_id_1, pass_rate=1.0)

        run_id_2 = storage.create_run(config_hash="hash2")
        storage.store_test_result(
            run_id=run_id_2,
            test_uuid=test_uuid,
            test_name="Trend Test",
            status="fail",
            severity="medium",
            reasoning="Failing",
        )
        storage.record_trend(test_uuid=test_uuid, run_id=run_id_2, pass_rate=0.6)

        trends = reporter.get_trend_data([test_uuid])

        assert len(trends[0].data_points) == 2
        assert trends[0].data_points[0]["pass_rate"] == 1.0
        assert trends[0].data_points[1]["pass_rate"] == 0.6

    def test_trend_chart_data_empty(self, reporter):
        """get_trend_data() should handle tests with no trend data."""
        trends = reporter.get_trend_data(["nonexistent-uuid"])

        assert len(trends) == 0

    def test_trend_chart_data_none_uuids(self, reporter):
        """get_trend_data() should handle None input."""
        trends = reporter.get_trend_data(None)

        assert trends == []

    def test_trend_data_includes_test_name(self, storage):
        """get_trend_data() should include test name."""
        reporter = Reporter(storage)

        test_uuid = "test-trend-1"

        run_id = storage.create_run(config_hash="hash1")
        storage.store_test_result(
            run_id=run_id,
            test_uuid=test_uuid,
            test_name="My Named Test",
            status="pass",
            severity=None,
            reasoning=None,
        )
        storage.record_trend(test_uuid=test_uuid, run_id=run_id, pass_rate=1.0)

        trends = reporter.get_trend_data([test_uuid])

        assert trends[0].test_name == "My Named Test"


class TestEdgeCases:
    """Tests for edge cases and error handling."""

    def test_empty_run(self, storage, reporter):
        """Reporter should handle runs with no test results."""
        run_id = storage.create_run(config_hash="empty")

        summary = reporter.get_run_summary(run_id)
        results = reporter.get_test_results(run_id)
        terminal = reporter.terminal_summary(run_id)
        json_out = reporter.json_export(run_id)
        html = reporter.html_report(run_id)

        assert summary.total_tests == 0
        assert len(results) == 0
        assert isinstance(terminal, str)
        assert json_out["summary"]["total_tests"] == 0
        assert isinstance(html, str)

    def test_test_with_no_responses(self, storage, reporter):
        """Reporter should handle tests with no response data."""
        run_id = storage.create_run(config_hash="no_responses")
        storage.store_test_result(
            run_id=run_id,
            test_uuid="test-no-resp",
            test_name="Test No Responses",
            status="pass",
            severity=None,
            reasoning=None,
        )

        results = reporter.get_test_results(run_id)

        assert len(results) == 1
        assert results[0].avg_latency_ms == 0.0
        assert results[0].total_tokens == 0
        assert results[0].iteration_count == 0

    def test_long_reasoning_truncation_terminal(self, storage, reporter):
        """terminal_summary() should truncate long reasoning text."""
        run_id = storage.create_run(config_hash="long_reason")
        long_reasoning = "A" * 200  # More than 100 chars
        storage.store_test_result(
            run_id=run_id,
            test_uuid="test-long",
            test_name="Test Long Reasoning",
            status="fail",
            severity="high",
            reasoning=long_reasoning,
        )

        terminal = reporter.terminal_summary(run_id)

        # Should be truncated with ellipsis
        assert "..." in terminal
        assert "A" * 150 not in terminal  # Not the full string

    def test_all_passing_run(self, storage, reporter):
        """Reporter should handle run with all passing tests."""
        run_id = storage.create_run(config_hash="all_pass")
        for i in range(5):
            storage.store_test_result(
                run_id=run_id,
                test_uuid=f"test-{i}",
                test_name=f"Test {i}",
                status="pass",
                severity=None,
                reasoning=None,
            )

        summary = reporter.get_run_summary(run_id)
        terminal = reporter.terminal_summary(run_id)

        assert summary.pass_rate == 1.0
        assert summary.by_severity == {}
        assert "FAILED TESTS" not in terminal

    def test_all_failing_run(self, storage, reporter):
        """Reporter should handle run with all failing tests."""
        run_id = storage.create_run(config_hash="all_fail")
        for i in range(3):
            storage.store_test_result(
                run_id=run_id,
                test_uuid=f"test-{i}",
                test_name=f"Test {i}",
                status="fail",
                severity="critical",
                reasoning=f"Failed {i}",
            )

        summary = reporter.get_run_summary(run_id)

        assert summary.pass_rate == 0.0
        assert summary.by_severity == {"critical": 3}
