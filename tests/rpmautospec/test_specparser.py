"""Tests for rpmautospec.specparser"""

import sys
from unittest import mock

import pytest

from rpmautospec.compat import rpm
from rpmautospec.specparser import RPMSpecParser, SpecParserError


class TestRPMSpecParser:
    """Test RPMSpecParser.query()"""

    def test_query_resets_logfile_to_dunder_stderr(self):
        """query() must reset rpm's log target to sys.__stderr__, not sys.stderr (#443).

        rpm.setLogFile() binds to the fd number of whatever it's given, via
        fdopen(), at call time - it doesn't keep a live reference to the Python
        object. If sys.stderr is a short-lived, fd-backed object (as it is under
        pytest's default --capture=fd, which replaces it per test), resetting
        to it in the finally block leaves rpm's log target bound to a fd that
        gets closed and reused by something unrelated once that object is torn
        down. sys.__stderr__ is set once at interpreter startup and never
        reassigned by capture frameworks, so it doesn't have this problem.
        """
        fake_spec = mock.Mock()
        fake_spec.sourceHeader.format.return_value = "0\n1.0-1\n"

        # A distinct object from sys.__stderr__, simulating pytest's per-test
        # capture buffer having replaced sys.stderr for the duration of the call.
        fake_captured_stderr = mock.Mock()

        with (
            mock.patch.object(sys, "stderr", fake_captured_stderr),
            mock.patch.object(rpm, "addMacro"),
            mock.patch.object(rpm, "expandMacro"),
            mock.patch.object(rpm, "spec", return_value=fake_spec),
            mock.patch.object(rpm, "setLogFile") as setLogFile_fn,
            mock.patch.object(rpm, "reloadConfig"),
        ):
            result = RPMSpecParser().query("/some/path", "test.spec")

        assert result == ("0", "1.0-1")
        # The last call in the finally block resets the log target. It must be
        # sys.__stderr__, and it must NOT be the fake per-test sys.stderr - that
        # object's fd is exactly what pytest is going to tear down and reuse.
        setLogFile_fn.assert_called_with(sys.__stderr__)
        assert mock.call(fake_captured_stderr) not in setLogFile_fn.call_args_list

    def test_query_resets_logfile_to_dunder_stderr_even_on_failure(self):
        """The same reset must happen in the finally block when _query() raises."""
        fake_captured_stderr = mock.Mock()

        with (
            mock.patch.object(sys, "stderr", fake_captured_stderr),
            mock.patch.object(rpm, "addMacro"),
            mock.patch.object(rpm, "expandMacro"),
            mock.patch.object(rpm, "spec", side_effect=ValueError("bad spec")),
            mock.patch.object(rpm, "setLogFile") as setLogFile_fn,
            mock.patch.object(rpm, "reloadConfig"),
        ):
            with pytest.raises(SpecParserError):
                RPMSpecParser().query("/some/path", "test.spec")

        setLogFile_fn.assert_called_with(sys.__stderr__)
        assert mock.call(fake_captured_stderr) not in setLogFile_fn.call_args_list
