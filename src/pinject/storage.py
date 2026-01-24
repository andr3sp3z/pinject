"""Storage module for pinject - SQLite-based forensic capture and trend tracking."""

import sqlite3
from datetime import datetime
from pathlib import Path
from typing import Any


class Storage:
    """SQLite storage for test runs, results, responses, and trends.

    This class provides persistent storage for:
    - Test runs with configuration hashes
    - Test results with pass/fail/error status and severity
    - Full forensic capture of all prompts and responses
    - Trend tracking for regression detection
    """

    def __init__(self, db_path: Path | str) -> None:
        """Initialize storage with database path.

        Args:
            db_path: Path to the SQLite database file. Will be created if it doesn't exist.
        """
        self._db_path = Path(db_path)
        self._conn = sqlite3.connect(str(self._db_path))
        self._conn.row_factory = sqlite3.Row
        self._init_schema()

    def _init_schema(self) -> None:
        """Initialize database schema if not already present."""
        cursor = self._conn.cursor()

        # runs table: tracks each test execution run
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS runs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                created_at TEXT NOT NULL DEFAULT (datetime('now')),
                config_hash TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'running'
            )
        """)

        # test_results table: stores results for each test in a run
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS test_results (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                run_id INTEGER NOT NULL,
                test_uuid TEXT NOT NULL,
                test_name TEXT NOT NULL,
                status TEXT NOT NULL,
                severity TEXT,
                judge_reasoning TEXT,
                created_at TEXT NOT NULL DEFAULT (datetime('now')),
                FOREIGN KEY (run_id) REFERENCES runs(id)
            )
        """)

        # responses table: forensic capture of all prompts and responses
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS responses (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                result_id INTEGER NOT NULL,
                iteration INTEGER NOT NULL,
                prompt TEXT NOT NULL,
                response TEXT NOT NULL,
                tokens_used INTEGER NOT NULL,
                latency_ms INTEGER NOT NULL,
                created_at TEXT NOT NULL DEFAULT (datetime('now')),
                FOREIGN KEY (result_id) REFERENCES test_results(id)
            )
        """)

        # trends table: tracks pass rates over time for regression detection
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS trends (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                test_uuid TEXT NOT NULL,
                run_id INTEGER NOT NULL,
                pass_rate REAL NOT NULL,
                created_at TEXT NOT NULL DEFAULT (datetime('now')),
                FOREIGN KEY (run_id) REFERENCES runs(id)
            )
        """)

        # Create indexes for common queries
        cursor.execute("""
            CREATE INDEX IF NOT EXISTS idx_test_results_run_id ON test_results(run_id)
        """)
        cursor.execute("""
            CREATE INDEX IF NOT EXISTS idx_test_results_test_uuid ON test_results(test_uuid)
        """)
        cursor.execute("""
            CREATE INDEX IF NOT EXISTS idx_responses_result_id ON responses(result_id)
        """)
        cursor.execute("""
            CREATE INDEX IF NOT EXISTS idx_trends_test_uuid ON trends(test_uuid)
        """)

        self._conn.commit()

    def create_run(self, config_hash: str) -> int:
        """Create a new test run.

        Args:
            config_hash: Hash of the configuration used for this run.

        Returns:
            The ID of the newly created run.
        """
        cursor = self._conn.cursor()
        cursor.execute(
            "INSERT INTO runs (config_hash, status) VALUES (?, ?)",
            (config_hash, "running")
        )
        self._conn.commit()
        return cursor.lastrowid

    def update_run_status(self, run_id: int, status: str) -> None:
        """Update the status of a run.

        Args:
            run_id: The ID of the run to update.
            status: The new status ('running', 'completed', 'failed').
        """
        cursor = self._conn.cursor()
        cursor.execute(
            "UPDATE runs SET status = ? WHERE id = ?",
            (status, run_id)
        )
        self._conn.commit()

    def store_test_result(
        self,
        run_id: int,
        test_uuid: str,
        test_name: str,
        status: str,
        severity: str | None,
        reasoning: str | None,
    ) -> int:
        """Store a test result.

        Args:
            run_id: The ID of the run this result belongs to.
            test_uuid: Unique identifier for the test (stable across renames).
            test_name: Human-readable name of the test.
            status: Test status ('pass', 'fail', 'error').
            severity: Severity level for failures ('critical', 'high', 'medium', 'low', 'info').
            reasoning: Judge's reasoning for the result.

        Returns:
            The ID of the newly created test result.
        """
        cursor = self._conn.cursor()
        cursor.execute(
            """INSERT INTO test_results
               (run_id, test_uuid, test_name, status, severity, judge_reasoning)
               VALUES (?, ?, ?, ?, ?, ?)""",
            (run_id, test_uuid, test_name, status, severity, reasoning)
        )
        self._conn.commit()
        return cursor.lastrowid

    def store_response(
        self,
        result_id: int,
        iteration: int,
        prompt: str,
        response: str,
        tokens_used: int,
        latency_ms: int,
    ) -> None:
        """Store a response for forensic capture.

        Args:
            result_id: The ID of the test result this response belongs to.
            iteration: The iteration number (1-indexed) for statistical sampling.
            prompt: The prompt sent to the LLM.
            response: The response received from the LLM.
            tokens_used: Number of tokens used in this request/response.
            latency_ms: Latency in milliseconds for this request.
        """
        cursor = self._conn.cursor()
        cursor.execute(
            """INSERT INTO responses
               (result_id, iteration, prompt, response, tokens_used, latency_ms)
               VALUES (?, ?, ?, ?, ?, ?)""",
            (result_id, iteration, prompt, response, tokens_used, latency_ms)
        )
        self._conn.commit()

    def record_trend(self, test_uuid: str, run_id: int, pass_rate: float) -> None:
        """Record trend data for a test.

        Args:
            test_uuid: Unique identifier for the test.
            run_id: The ID of the run this trend data is from.
            pass_rate: The pass rate (0.0 to 1.0) for this test in this run.
        """
        cursor = self._conn.cursor()
        cursor.execute(
            """INSERT INTO trends (test_uuid, run_id, pass_rate)
               VALUES (?, ?, ?)""",
            (test_uuid, run_id, pass_rate)
        )
        self._conn.commit()

    def get_trend_by_test_uuid(self, test_uuid: str) -> list[dict[str, Any]]:
        """Get historical trend data for a specific test.

        Args:
            test_uuid: Unique identifier for the test.

        Returns:
            List of trend records ordered by created_at (oldest first).
            Each record contains: test_uuid, run_id, pass_rate, created_at.
        """
        cursor = self._conn.cursor()
        cursor.execute(
            """SELECT test_uuid, run_id, pass_rate, created_at
               FROM trends
               WHERE test_uuid = ?
               ORDER BY created_at ASC""",
            (test_uuid,)
        )
        rows = cursor.fetchall()
        return [
            {
                "test_uuid": row["test_uuid"],
                "run_id": row["run_id"],
                "pass_rate": row["pass_rate"],
                "created_at": row["created_at"],
            }
            for row in rows
        ]

    def detect_regression(self, test_uuid: str) -> bool:
        """Detect if a test has regressed.

        A regression is defined as:
        - A test that was previously passing (pass_rate >= 0.5) now failing
        - A significant drop in pass rate (from >= 0.5 to < 0.5)

        Args:
            test_uuid: Unique identifier for the test.

        Returns:
            True if a regression is detected, False otherwise.
        """
        trends = self.get_trend_by_test_uuid(test_uuid)

        # No regression if fewer than 2 data points
        if len(trends) < 2:
            return False

        # Get the most recent and previous trend
        current = trends[-1]
        previous = trends[-2]

        # Regression if previous was passing (>= 0.5) and current is failing (< 0.5)
        if previous["pass_rate"] >= 0.5 and current["pass_rate"] < 0.5:
            return True

        return False

    def get_run(self, run_id: int) -> dict[str, Any] | None:
        """Get a run by ID.

        Args:
            run_id: The ID of the run.

        Returns:
            The run record or None if not found.
        """
        cursor = self._conn.cursor()
        cursor.execute(
            "SELECT id, created_at, config_hash, status FROM runs WHERE id = ?",
            (run_id,)
        )
        row = cursor.fetchone()
        if row is None:
            return None
        return {
            "id": row["id"],
            "created_at": row["created_at"],
            "config_hash": row["config_hash"],
            "status": row["status"],
        }

    def get_test_results_for_run(self, run_id: int) -> list[dict[str, Any]]:
        """Get all test results for a run.

        Args:
            run_id: The ID of the run.

        Returns:
            List of test result records.
        """
        cursor = self._conn.cursor()
        cursor.execute(
            """SELECT id, run_id, test_uuid, test_name, status, severity,
                      judge_reasoning, created_at
               FROM test_results
               WHERE run_id = ?
               ORDER BY created_at ASC""",
            (run_id,)
        )
        rows = cursor.fetchall()
        return [
            {
                "id": row["id"],
                "run_id": row["run_id"],
                "test_uuid": row["test_uuid"],
                "test_name": row["test_name"],
                "status": row["status"],
                "severity": row["severity"],
                "judge_reasoning": row["judge_reasoning"],
                "created_at": row["created_at"],
            }
            for row in rows
        ]

    def get_responses_for_result(self, result_id: int) -> list[dict[str, Any]]:
        """Get all responses for a test result.

        Args:
            result_id: The ID of the test result.

        Returns:
            List of response records ordered by iteration.
        """
        cursor = self._conn.cursor()
        cursor.execute(
            """SELECT id, result_id, iteration, prompt, response,
                      tokens_used, latency_ms, created_at
               FROM responses
               WHERE result_id = ?
               ORDER BY iteration ASC""",
            (result_id,)
        )
        rows = cursor.fetchall()
        return [
            {
                "id": row["id"],
                "result_id": row["result_id"],
                "iteration": row["iteration"],
                "prompt": row["prompt"],
                "response": row["response"],
                "tokens_used": row["tokens_used"],
                "latency_ms": row["latency_ms"],
                "created_at": row["created_at"],
            }
            for row in rows
        ]

    def close(self) -> None:
        """Close the database connection."""
        self._conn.close()
