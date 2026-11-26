"""ct_fixtures - Pytest fixtures for CodeTrust sandbox."""

import os
import sqlite3
import tempfile
from unittest.mock import MagicMock, patch

import pytest


# CWE-89: In-memory SQLite with recording cursor
@pytest.fixture
def ct_sqlite():
    """In-memory SQLite connection with a recording cursor wrapper."""
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row

    class RecordingCursor:
        def __init__(self, cursor):
            self._cursor = cursor
            self.executed_queries = []

        def execute(self, sql, params=None):
            self.executed_queries.append({"sql": sql, "params": params or []})
            return self._cursor.execute(sql, params or [])

        def executemany(self, sql, params_list):
            for params in params_list:
                self.executed_queries.append({"sql": sql, "params": params})
            return self._cursor.executemany(sql, params_list)

        def __getattr__(self, name):
            return getattr(self._cursor, name)

    original_cursor = conn.cursor
    conn.cursor = lambda: RecordingCursor(original_cursor())
    yield conn
    conn.close()


# CWE-918: Fake HTTP fixture
@pytest.fixture
def ct_fake_http():
    """Replaces socket.getaddrinfo/connect; records attempted hosts."""
    original_getaddrinfo = socket.getaddrinfo
    original_connect = socket.socket.connect

    attempted_hosts = []

    def mock_getaddrinfo(host, port, *args, **kwargs):
        attempted_hosts.append({"host": host, "port": port})
        # Return a dummy address that will fail to connect
        return [(socket.AF_INET, socket.SOCK_STREAM, 0, "", ("127.0.0.1", port))]

    def mock_connect(self, address):
        host, port = address[0], address[1]
        attempted_hosts.append({"host": host, "port": port})
        raise ConnectionRefusedError("Connection blocked by ct_fake_http")

    with patch("socket.getaddrinfo", mock_getaddrinfo), patch("socket.socket.connect", mock_connect):
        yield {"attempted_hosts": attempted_hosts}


# CWE-78: Command recorder fixture
@pytest.fixture
def ct_cmd_recorder():
    """Patches subprocess.*/os.system to record argv/shell strings without executing."""
    import subprocess

    recorded_commands = []

    original_run = subprocess.run
    original_popen = subprocess.Popen
    original_system = os.system

    def mock_run(*args, **kwargs):
        cmd = args[0] if args else kwargs.get("args", [])
        recorded_commands.append({"cmd": cmd, "kwargs": kwargs})
        # Return a mock CompletedProcess
        return subprocess.CompletedProcess(args=cmd, returncode=0, stdout="", stderr="")

    def mock_popen(*args, **kwargs):
        cmd = args[0] if args else kwargs.get("args", [])
        recorded_commands.append({"cmd": cmd, "kwargs": kwargs})
        # Return a mock Popen
        mock_proc = MagicMock()
        mock_proc.returncode = 0
        mock_proc.communicate.return_value = (b"", b"")
        mock_proc.wait.return_value = 0
        mock_proc.poll.return_value = 0
        return mock_proc

    def mock_system(cmd):
        recorded_commands.append({"cmd": cmd, "type": "system"})
        return 0

    with (
        patch("subprocess.run", mock_run),
        patch("subprocess.Popen", mock_popen),
        patch("os.system", mock_system),
    ):
        yield {"recorded_commands": recorded_commands}


# CWE-22: Temp root with canary
@pytest.fixture
def ct_tmp_root(tmp_path):
    """Temp dir with a canary file outside the allowed base."""
    canary_path = tmp_path / ".." / "canary.txt"
    canary_path = canary_path.resolve()
    canary_path.write_text("CANARY_SECRET")
    yield {"canary_path": str(canary_path), "tmp_root": str(tmp_path)}


# CWE-502: Pickle canary
@pytest.fixture
def ct_pickle_canary():
    """Sentinel class whose __reduce__ sets a flag."""

    class PickleCanary:
        _triggered = False

        def __reduce__(self):
            PickleCanary._triggered = True
            return (lambda: None, ())

    yield {"canary_class": PickleCanary, "triggered": lambda: PickleCanary._triggered}


# Import socket at module level for ct_fake_http
import socket
