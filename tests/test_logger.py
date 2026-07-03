"""Tests for ExecutionLogger — focusing on bug #8 (ID collisions)."""

import pytest

from agentblocks.engine.logger import ExecutionLogger


class TestExecutionLoggerIdUniqueness:
    def test_concurrent_execution_ids_are_unique(self, tmp_path):
        """Two ExecutionLoggers started in the same wall-clock second
        must produce distinct execution IDs."""
        ids = []
        for _ in range(20):
            logger = ExecutionLogger(log_dir=tmp_path)
            ids.append(logger.start_execution("wf", "wf.yaml"))

        assert len(set(ids)) == len(ids), f"Duplicate IDs found: {ids}"

    def test_id_format_has_random_suffix(self, tmp_path):
        """Execution ID format: YYYYMMDD_HHMMSS_<6 hex chars>."""
        logger = ExecutionLogger(log_dir=tmp_path)
        eid = logger.start_execution("wf", "wf.yaml")
        parts = eid.split("_")
        assert len(parts) == 3, f"Expected 3 _-separated parts, got {parts}"
        assert len(parts[0]) == 8, "date part should be YYYYMMDD"
        assert len(parts[1]) == 6, "time part should be HHMMSS"
        assert len(parts[2]) == 6, "suffix should be 6 hex chars"
        int(parts[2], 16)  # raises if not hex
