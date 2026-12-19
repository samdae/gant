"""Windows database guard tests. No live data directory or application database is used."""

import importlib.util
import io
import os
import secrets
import socket
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch


SPEC = importlib.util.spec_from_file_location(
    "database_guard", Path(__file__).resolve().parents[1] / "scripts/database-guard.py"
)
guard = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(guard)


def fixture(root, tools, port=54321):
    cluster = guard.Cluster(root, port, tools, ("Local\\GuardTest" + secrets.token_hex(12),))
    (root / "logs").mkdir()
    return cluster


class GuardTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name).resolve()
        self.cluster = fixture(root, root / "tools")
        self.cluster.tools.mkdir()
        self.cluster.control.touch()
        (self.cluster.tools / "postgres.exe").touch()
        data = self.cluster.data
        (data / "global").mkdir(parents=True)
        (data / "global/pg_control").touch()
        (data / "postgresql.conf").touch()
        (data / "PG_VERSION").write_text("17", encoding="ascii")
        self.pid = data / "postmaster.pid"
        self.record = f"123\n{data}\n12345\n54321\n\n127.0.0.1\n\nready   \n"
        self.pid.write_text(self.record, encoding="utf-8")
        self.sleep = self.enterContext(patch.object(guard.time, "sleep"))

    def test_healthy_and_transition_never_bind_or_launch(self):
        with (
            patch.object(guard, "process_alive", return_value=True) as proc,
            patch.object(guard, "launcher_lock") as launcher,
            patch.object(guard, "check_port") as port,
            patch.object(guard.subprocess, "run") as run,
        ):
            self.assertEqual(guard.check(self.cluster), "healthy")
            proc.assert_called_once_with(123, self.cluster.tools / "postgres.exe")
            self.pid.write_text(self.record.replace("ready", "starting"), encoding="utf-8")
            self.assertEqual(guard.check(self.cluster), "transitioning")
            self.sleep.assert_not_called()
            launcher.assert_not_called()
            port.assert_not_called()
            run.assert_not_called()

    def test_wrong_cluster_pid_data_or_port_rejected(self):
        for old, new in (("54321", "54322"), ("127.0.0.1", "*"), ("pgdata", "other"), ("123", "-1")):
            self.pid.write_text(self.record.replace(old, new), encoding="utf-8")
            with self.subTest(old=old), self.assertRaises(guard.Deferred):
                guard.check(self.cluster)
        self.pid.write_text(self.record, encoding="utf-8")
        (self.cluster.data / "PG_VERSION").write_text("16", encoding="ascii")
        with self.assertRaises(guard.Deferred):
            guard.check(self.cluster)

    def test_dead_pid_rechecked_under_lock_and_stale_file_left_to_pg_ctl(self):
        with (
            patch.object(guard, "process_alive", side_effect=[False, True, False, False, True]),
            patch.object(guard, "launcher_lock") as launcher,
            patch.object(guard, "start") as start,
        ):
            self.assertEqual(guard.check(self.cluster), "healthy")
            launcher.assert_called_once_with(self.cluster.mutexes[0])
            start.assert_not_called()
            self.assertEqual(guard.check(self.cluster), "healthy")
            start.assert_called_once_with(self.cluster)
            self.assertEqual(self.pid.read_text(encoding="utf-8"), self.record)

    def test_backoff_bounded_and_secret_never_logged(self):
        self.sleep.side_effect = [None] * 6 + [KeyboardInterrupt()]
        with (
            patch.object(guard, "check", side_effect=OSError("secret")),
            self.assertLogs(guard.LOG, level="WARNING") as logs,
            self.assertRaises(KeyboardInterrupt),
        ):
            guard.monitor(self.cluster, False)
        self.assertEqual([c.args[0] for c in self.sleep.call_args_list], [30, 60, 120, 240, 300, 300, 300])
        self.assertEqual(len(logs.output), 1)
        self.assertNotIn("secret", logs.output[0])

    @unittest.skipUnless(os.name == "nt", "Windows process and socket checks")
    def test_wrong_process_and_occupied_port_are_not_restarted(self):
        with self.assertRaises(guard.Deferred):
            guard.process_alive(os.getpid(), self.cluster.tools / "postgres.exe")
        with socket.socket() as listener, patch.object(guard.subprocess, "run") as run:
            listener.bind((guard.LOOPBACK, 0))
            listener.listen(1)
            with self.assertRaises(guard.Deferred):
                guard.start(guard.Cluster(self.cluster.runtime, listener.getsockname()[1],
                                          self.cluster.tools, self.cluster.mutexes))
            run.assert_not_called()

    @unittest.skipUnless(os.name == "nt", "Windows process creation")
    def test_hidden_recovery_timeout_is_isolated(self):
        with (
            patch.object(guard, "inspect", side_effect=["absent", "absent", "healthy"]),
            patch.object(guard, "check_port"),
            patch.object(guard.subprocess, "run", side_effect=subprocess.TimeoutExpired("secret", 105)) as run,
            patch.dict(os.environ, {"PGPASSWORD": "secret"}),
            patch.object(sys, "stdout", io.StringIO()) as stream,
            self.assertLogs(guard.LOG, level="WARNING") as logs,
        ):
            self.assertFalse(guard.monitor(self.cluster, True))
            self.assertTrue(guard.monitor(self.cluster, True))
            self.assertNotIn("secret", stream.getvalue() + str(logs.output))
            self.assertEqual(run.call_args.kwargs["creationflags"], subprocess.CREATE_NO_WINDOW)
            self.assertEqual(run.call_args.args[0][1:5], ["start", "-w", "-t", "90"])
            self.assertNotIn("PGPASSWORD", run.call_args.kwargs["env"])


@unittest.skipUnless(os.name == "nt" and os.getenv("PG_TEST_BINDIR"), "private PostgreSQL 17 binaries required")
class TemporaryServerTests(unittest.TestCase):
    def test_recover_down_temporary_cluster_and_detect_live_process(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name).resolve()
        tools = Path(os.environ["PG_TEST_BINDIR"]).resolve()
        with socket.socket() as sock:
            sock.bind((guard.LOOPBACK, 0))
            cluster = fixture(root, tools, sock.getsockname()[1])
        pwfile = root / "password"
        pwfile.write_text(secrets.token_hex(32), encoding="ascii")
        hidden = dict(creationflags=subprocess.CREATE_NO_WINDOW, stdout=subprocess.DEVNULL, timeout=100)
        subprocess.run([
            tools / "initdb.exe", "-D", cluster.data, "-U", "test", "--auth=scram-sha-256",
            "--pwfile", pwfile, "--locale=C", "--encoding=UTF8",
        ], check=True, **hidden)

        def stop_temp():
            if (cluster.data / "postmaster.pid").exists():
                subprocess.run([cluster.control, "stop", "-D", cluster.data, "-m", "fast", "-w"], check=True, **hidden)

        self.addCleanup(stop_temp)
        for _ in range(2):
            self.assertEqual(guard.inspect(cluster), "absent")
            self.assertEqual(guard.check(cluster), "healthy")
            with patch.object(guard, "start", side_effect=AssertionError("unexpected repeated start")):
                self.assertEqual(guard.check(cluster), "healthy")
            stop_temp()
