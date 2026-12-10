"""Unit tests for rotating file logging, stream redirection, exception hooks, and @safe logging."""
from __future__ import annotations

import logging
import sqlite3
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from controller.common import safe                            # noqa: E402
from services import app_logging                              # noqa: E402


class LoggingTestCase(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="finance_log_test_")
        self.addCleanup(self._tmp.cleanup)                    # runs LAST (LIFO)...
        self.addCleanup(app_logging.shutdown_logging)         # ...after closing log handlers (required on Windows)
        self.folder = Path(self._tmp.name) / "logs"
        self.log_file = app_logging.setup_logging(self.folder, console=False)
        self.log = logging.getLogger("financetracker.test")

    def text(self) -> str:
        return self.log_file.read_text(encoding="utf-8")


class TestSetup(LoggingTestCase):
    def test_creates_the_log_file_in_the_given_folder(self):
        self.assertEqual(self.log_file, self.folder / "app.log")
        self.assertTrue(self.log_file.exists())
        self.assertEqual(app_logging.get_log_dir(), self.folder)

    def test_writes_greek_text_with_level_and_logger_name(self):
        self.log.error("Δοκιμή σφάλματος")
        text = self.text()
        self.assertIn("Δοκιμή σφάλματος", text)
        self.assertIn("[ERROR]", text)
        self.assertIn("financetracker.test", text)

    def test_exceptions_are_logged_with_traceback(self):
        try:
            raise ValueError("boom")
        except ValueError:
            self.log.exception("κάτι χάλασε")
        self.assertIn("Traceback", self.text())
        self.assertIn("ValueError: boom", self.text())

    def test_calling_setup_twice_does_not_duplicate_lines(self):
        app_logging.setup_logging(self.folder, console=False)
        self.log.error("μοναδική γραμμή")
        self.assertEqual(self.text().count("μοναδική γραμμή"), 1)

    def test_old_files_are_rotated_and_limited(self):
        with mock.patch.object(app_logging, "MAX_BYTES", 300):
            app_logging.setup_logging(self.folder, console=False)
        for i in range(200):
            self.log.error("γραμμή αριθμός %d με λίγο παραπάνω κείμενο", i)
        files = sorted(p.name for p in self.folder.glob("app.log*"))
        self.assertEqual(files, ["app.log", "app.log.1", "app.log.2"])


class TestStreams(LoggingTestCase):
    def test_stream_to_logger_buffers_partial_lines(self):
        stream = app_logging._StreamToLogger(logging.getLogger("financetracker.stdout"), logging.INFO)
        stream.write("πρώτη\nδεύ")
        stream.write("τερη\n\n")
        text = self.text()
        self.assertIn("πρώτη", text)
        self.assertIn("δεύτερη", text)
        self.assertNotIn("δεύ\n", text)                       # partial line buffered until newline

    def test_missing_streams_are_replaced_and_printing_reaches_the_log(self):
        with mock.patch.object(sys, "stdout", None), mock.patch.object(sys, "stderr", None):
            app_logging.redirect_missing_streams()
            self.assertIsInstance(sys.stdout, app_logging._StreamToLogger)
            self.assertIsInstance(sys.stderr, app_logging._StreamToLogger)
            print("[migration] δοκιμαστικό μήνυμα")
        self.assertIn("[migration] δοκιμαστικό μήνυμα", self.text())

    def test_existing_streams_are_left_alone(self):
        before_out, before_err = sys.stdout, sys.stderr
        app_logging.redirect_missing_streams()
        self.assertIs(sys.stdout, before_out)
        self.assertIs(sys.stderr, before_err)


class TestHooks(LoggingTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.addCleanup(setattr, sys, "excepthook", sys.excepthook)
        self.addCleanup(setattr, threading, "excepthook", threading.excepthook)
        app_logging.install_exception_hooks()

    def test_unhandled_exception_is_logged_as_critical(self):
        sys.excepthook(RuntimeError, RuntimeError("fatal x"), None)
        self.assertIn("[CRITICAL]", self.text())
        self.assertIn("fatal x", self.text())

    def test_exception_in_a_thread_is_logged(self):
        def work():
            raise RuntimeError("thread boom")
        t = threading.Thread(target=work, name="worker-1")
        t.start()
        t.join()
        self.assertIn("thread boom", self.text())
        self.assertIn("worker-1", self.text())


class TestOpenFolder(LoggingTestCase):
    def test_returns_true_when_the_folder_opens(self):
        with mock.patch.object(app_logging, "_launch_folder") as launch:
            self.assertTrue(app_logging.open_log_folder())
        launch.assert_called_once_with(self.folder)

    def test_returns_false_and_logs_when_it_cannot_open(self):
        with mock.patch.object(app_logging, "_launch_folder", side_effect=OSError("no file manager")):
            self.assertFalse(app_logging.open_log_folder())
        self.assertIn("no file manager", self.text())


class TestSafeLogging(LoggingTestCase):
    def test_database_errors_are_logged_with_traceback_and_still_return_a_failed_result(self):
        @safe
        def boom():
            raise sqlite3.OperationalError("locked")

        res = boom()
        self.assertFalse(res.ok)
        self.assertIn("locked", res.message)
        self.assertIn("Traceback", self.text())
        self.assertIn("locked", self.text())

    def test_permission_errors_are_logged_as_warnings(self):
        @safe
        def denied():
            raise PermissionError("export.xlsx")

        self.assertFalse(denied().ok)
        self.assertIn("[WARNING]", self.text())
        self.assertIn("export.xlsx", self.text())

    def test_validation_errors_are_not_logged(self):
        @safe
        def invalid():
            raise ValueError("Συμπλήρωσε το ποσό")

        self.assertFalse(invalid().ok)
        self.assertNotIn("Συμπλήρωσε το ποσό", self.text())


if __name__ == "__main__":
    unittest.main(verbosity=2)