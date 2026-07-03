"""Tests for the Monitor agent's error pattern detection."""

import pytest
from agentblocks.heal.agents.monitor import MonitorAgent


class TestMonitorPatterns:
    def setup_method(self):
        self.monitor = MonitorAgent()

    def test_python_traceback(self):
        output = (
            "Traceback (most recent call last):\n"
            '  File "test.py", line 5, in <module>\n'
            "    x = d['key']\n"
            "KeyError: 'key'\n"
        )
        self.monitor.feed(output)
        err = self.monitor.consume_error()
        assert err is not None
        assert "KeyError" in err.error_type

    def test_file_not_found(self):
        self.monitor.feed("FileNotFoundError: [Errno 2] No such file or directory: 'x.csv'\n")
        err = self.monitor.consume_error()
        assert err is not None

    def test_module_not_found(self):
        self.monitor.feed("ModuleNotFoundError: No module named 'nonexistent'\n")
        err = self.monitor.consume_error()
        assert err is not None

    def test_no_error_on_clean_output(self):
        self.monitor.feed("Processing complete.\n200 rows written.\n")
        assert self.monitor.consume_error() is None

    def test_command_tracking(self):
        self.monitor.track_command("python test.py")
        self.monitor.track_command("ls -la")
        self.monitor.feed("FileNotFoundError: missing\n")
        err = self.monitor.consume_error()
        assert err is not None
        assert err.command == "ls -la"

    def test_connection_error(self):
        self.monitor.feed("ConnectionRefusedError: [Errno 111] Connection refused\n")
        err = self.monitor.consume_error()
        assert err is not None

    def test_memory_error(self):
        self.monitor.feed("MemoryError: unable to allocate array\n")
        err = self.monitor.consume_error()
        assert err is not None

    def test_permission_denied(self):
        self.monitor.feed("Permission denied: '/etc/shadow'\n")
        err = self.monitor.consume_error()
        assert err is not None

    def test_consume_clears_error(self):
        self.monitor.feed("KeyError: 'x'\n")
        assert self.monitor.consume_error() is not None
        assert self.monitor.consume_error() is None
