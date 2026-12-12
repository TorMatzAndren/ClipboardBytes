"""Actual ClipboardBytes native application lifecycle."""

import json
import os
import sqlite3
import subprocess
import sys
import time
import unittest

from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from PyQt6.QtCore import QEventLoop, QTimer
from PyQt6.QtWidgets import QApplication

import clipboardbytes

from clipboard_signal import ClipboardSignal

import test_native_delivery as fixtures


class NativeConfigurationTests(unittest.TestCase):
    def test_missing_native_executable_fails_closed(self):
        with (
            patch.dict(
                os.environ,
                {
                    "CLIPBOARDBYTES_NATIVE_EXECUTABLE":
                        "/nonexistent/catcopy-native",
                },
            ),
            patch.object(
                sys,
                "argv",
                [
                    "clipboardbytes",
                    "--headless",
                    "--native-history",
                ],
            ),
            patch.object(
                clipboardbytes,
                "QApplication",
                side_effect=AssertionError(
                    "Graphical application must not start"
                ),
            ),
            patch.object(
                clipboardbytes,
                "OrderedClipboardRegisterWriter",
                side_effect=AssertionError(
                    "Legacy writer must not start"
                ),
            ),
        ):
            self.assertEqual(
                clipboardbytes.main(),
                2,
            )


class PresentationOnlyTests(unittest.TestCase):
    def test_native_presentation_does_not_emit_observations(self):
        app = QApplication.instance()

        if app is None:
            app = QApplication([])

        clipboard = ClipboardSignal(
            app,
            history_enabled=False,
        )

        observations = []
        presentations = []

        clipboard.observation_ready.connect(
            observations.append
        )

        clipboard.payload_changed.connect(
            presentations.append
        )

        app.clipboard().setText(
            "Native presentation-only fixture"
        )

        clipboard._on_clipboard_changed()

        loop = QEventLoop()

        QTimer.singleShot(200, loop.quit)
        loop.exec()

        self.assertEqual(observations, [])
        self.assertTrue(presentations)

        clipboard._refresh_observed_change()

        self.assertEqual(observations, [])

        clipboard._presentation_timer.stop()


@unittest.skipUnless(
    os.environ.get("CATCOPY_TEST_NATIVE_BINARY")
    and os.environ.get("CATCOPY_TEST_REGISTER"),
    "Actual native and Register candidates required",
)
class NativeApplicationTests(unittest.TestCase):
    def setUp(self):
        self.fixture = (
            fixtures.NativeDeliveryIntegrationTests(
                "test_exact_multimedia_ingestion"
            )
        )

        self.addCleanup(self.fixture.doCleanups)
        self.fixture.setUp()

    def count(self):
        database = (
            self.fixture.register_root
            / "clipboard_register.sqlite3"
        )

        if not database.exists():
            return 0

        with closing(
            sqlite3.connect(database)
        ) as connection:
            return connection.execute(
                "SELECT COUNT(*) FROM observations"
            ).fetchone()[0]

    def test_actual_headless_application(self):
        identities = [
            self.fixture.publish(
                f"Application backlog {index}".encode(),
                "text/plain",
            )
            for index in range(5)
        ]

        environment = os.environ.copy()

        for name in (
            "DISPLAY",
            "XAUTHORITY",
            "WAYLAND_DISPLAY",
            "QT_QPA_PLATFORM",
            "DBUS_SESSION_BUS_ADDRESS",
        ):
            environment.pop(name, None)

        environment.update({
            "CATCOPY_STORE":
                str(self.fixture.store),
            "CLIPBOARDBYTES_NATIVE_EXECUTABLE":
                fixtures.BINARY,
            "CLIPBOARDBYTES_NATIVE_REGISTER":
                fixtures.REGISTER,
        })

        # Exercise the actual main() entry point.
        # A test-only timer provides graceful shutdown.
        harness = """
from PyQt6.QtCore import QCoreApplication, QTimer
import clipboardbytes
import sys

class TestApplication(QCoreApplication):
    def exec(self):
        QTimer.singleShot(3500, self.quit)
        return super().exec()

def forbidden(*args, **kwargs):
    raise AssertionError(
        "Graphical acquisition or legacy writer started"
    )

clipboardbytes.QCoreApplication = TestApplication
clipboardbytes.QApplication = forbidden
clipboardbytes.ClipboardSignal = forbidden
clipboardbytes.OrderedClipboardRegisterWriter = forbidden

sys.argv = [
    "clipboardbytes",
    "--headless",
    "--native-history",
]

raise SystemExit(clipboardbytes.main())
"""

        process = subprocess.Popen(
            [
                sys.executable,
                "-B",
                "-c",
                harness,
            ],
            env=environment,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )

        try:
            deadline = time.monotonic() + 2.5

            while self.count() < 5:
                self.assertIsNone(process.poll())

                self.assertLess(
                    time.monotonic(),
                    deadline,
                )

                time.sleep(0.02)

            identities.append(
                self.fixture.publish(
                    b"Live application publication",
                    "text/plain",
                )
            )

            stdout, stderr = process.communicate(
                timeout=6
            )

            self.assertEqual(
                process.returncode,
                0,
                (stdout, stderr),
            )

        finally:
            if process.poll() is None:
                process.kill()
                process.communicate(timeout=5)

        self.assertEqual(self.count(), 6)

        self.assertEqual(
            self.fixture.reader.pending(),
            [],
        )

        database = (
            self.fixture.register_root
            / "clipboard_register.sqlite3"
        )

        with closing(
            sqlite3.connect(database)
        ) as connection:
            rows = connection.execute(
                """
                SELECT publication_id
                FROM publication_receipts
                ORDER BY observation_id
                """
            ).fetchall()

        self.assertEqual(
            [row[0] for row in rows],
            identities,
        )


if __name__ == "__main__":
    unittest.main()
