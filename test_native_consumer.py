"""Actual native event-driven history delivery acceptance."""

import json
import os
import sqlite3
import time
import unittest

from contextlib import closing
from unittest.mock import patch

from PyQt6.QtCore import QEventLoop, QTimer
from PyQt6.QtWidgets import QApplication

from native_consumer import NativeConsumer

import test_native_delivery as fixtures


@unittest.skipUnless(
    os.environ.get("CATCOPY_TEST_NATIVE_BINARY")
    and os.environ.get("CATCOPY_TEST_REGISTER"),
    "Actual native and Register candidates required",
)
class NativeConsumerTests(unittest.TestCase):
    def setUp(self):
        self.app = QApplication.instance()

        if self.app is None:
            self.app = QApplication([])

        self.fixture = (
            fixtures.NativeDeliveryIntegrationTests(
                "test_exact_multimedia_ingestion"
            )
        )

        self.addCleanup(self.fixture.doCleanups)
        self.fixture.setUp()

        self.consumer = NativeConsumer(
            self.fixture.delivery,
            retry_initial_ms=100,
            retry_maximum_ms=800,
        )

        self.addCleanup(self.consumer.close)

        self.results = []
        self.faults = []

        self.consumer.delivered.connect(
            self.results.append
        )

        self.consumer.fault.connect(
            self.faults.append
        )

    def wait(self, predicate, timeout_ms=8000):
        # Polling is confined to the test harness.
        loop = QEventLoop()
        deadline = (
            time.monotonic() + timeout_ms / 1000
        )

        timer = QTimer()
        timer.setInterval(10)

        def evaluate():
            if (
                predicate()
                or time.monotonic() >= deadline
            ):
                loop.quit()

        timer.timeout.connect(evaluate)

        if not predicate():
            timer.start()
            loop.exec()
            timer.stop()

        self.assertTrue(
            predicate(),
            "Acceptance condition timed out",
        )

    def pause(self, milliseconds):
        loop = QEventLoop()

        QTimer.singleShot(
            milliseconds,
            loop.quit,
        )

        loop.exec()

    def quiescent(self):
        return (
            self.consumer.ready
            and not self.consumer.busy
            and not self.consumer.retry_pending
        )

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

    def test_startup_backlog_and_live_publication(self):
        identities = [
            self.fixture.publish(
                f"Startup backlog {index}".encode(),
                "text/plain",
            )
            for index in range(8)
        ]

        self.fixture.native("--clear")

        self.consumer.start()

        self.wait(
            lambda: (
                self.quiescent()
                and len(self.results) == 8
            )
        )

        self.assertEqual(
            [
                result.publication_id
                for result in self.results
            ],
            identities,
        )

        self.assertTrue(
            all(
                result.acknowledged
                for result in self.results
            )
        )

        identity = self.fixture.publish(
            b"Live publication",
            "text/plain",
        )

        self.wait(
            lambda: (
                self.quiescent()
                and len(self.results) == 9
            )
        )

        self.assertEqual(
            self.results[-1].publication_id,
            identity,
        )

        self.assertEqual(self.count(), 9)

        self.assertEqual(
            self.fixture.reader.pending(),
            [],
        )

    def test_healthy_idle_does_not_enumerate(self):
        with patch.object(
            self.fixture.reader,
            "pending",
            wraps=self.fixture.reader.pending,
        ) as pending:
            self.consumer.start()

            self.wait(self.quiescent)

            calls = pending.call_count

            self.assertGreaterEqual(calls, 1)

            self.pause(500)

            self.assertEqual(
                pending.call_count,
                calls,
            )

            self.assertFalse(
                self.consumer.retry_pending
            )

    def test_failure_recovers_without_new_publication(self):
        identity = self.fixture.publish(
            b"Transient Register failure",
            "text/plain",
        )

        original = self.fixture.register.record_native
        attempts = 0

        def record(native):
            nonlocal attempts

            attempts += 1

            if attempts == 1:
                return {
                    "ok": False,
                    "error": "synthetic_failure",
                }

            return original(native)

        with patch.object(
            self.fixture.register,
            "record_native",
            side_effect=record,
        ):
            self.consumer.start()

            self.wait(
                lambda: (
                    self.quiescent()
                    and len(self.results) == 2
                )
            )

        self.assertFalse(
            self.results[0].acknowledged
        )

        self.assertTrue(
            self.results[1].acknowledged
        )

        self.assertEqual(
            self.results[1].publication_id,
            identity,
        )

        self.assertEqual(attempts, 2)
        self.assertEqual(self.count(), 1)

    def test_publications_during_slow_delivery(self):
        identity = self.fixture.publish(
            b"Slow initial observation",
            "text/plain",
        )

        original = self.fixture.register.record_native

        def record(native):
            if native.publication_id == identity:
                time.sleep(0.35)

            return original(native)

        with patch.object(
            self.fixture.register,
            "record_native",
            side_effect=record,
        ):
            self.consumer.start()

            self.wait(
                lambda: self.consumer.busy
            )

            # The GUI event loop remains responsive
            # while ingestion is deliberately delayed.
            heartbeat = []

            QTimer.singleShot(
                20,
                lambda: heartbeat.append(True),
            )

            self.pause(50)

            self.assertEqual(
                heartbeat,
                [True],
            )

            self.assertTrue(
                self.consumer.busy
            )

            for index in range(12):
                self.fixture.publish(
                    f"Burst {index}".encode(),
                    "text/plain",
                )

            self.wait(
                lambda: (
                    self.quiescent()
                    and len(self.results) == 13
                )
            )

        self.assertTrue(
            all(
                result.acknowledged
                for result in self.results
            )
        )

        self.assertEqual(self.count(), 13)

        self.assertEqual(
            self.fixture.reader.pending(),
            [],
        )

    def test_watch_process_recovers(self):
        self.consumer.start()
        self.wait(self.quiescent)

        previous = (
            self.consumer._watch.processId()
        )

        self.assertGreater(previous, 0)

        self.consumer._watch.kill()

        self.wait(
            lambda: bool(self.faults)
        )

        self.fixture.publish(
            b"Publication during watcher outage",
            "text/plain",
        )

        self.wait(
            lambda: (
                self.quiescent()
                and len(self.results) == 1
            )
        )

        self.assertTrue(
            self.results[0].acknowledged
        )

        self.assertNotEqual(
            self.consumer._watch.processId(),
            previous,
        )

        self.assertEqual(self.count(), 1)

    def test_shutdown_releases_owned_watcher(self):
        self.consumer.start()
        self.wait(self.quiescent)

        pid = self.consumer._watch.processId()

        self.assertGreater(pid, 0)

        self.consumer.close()
        self.pause(150)

        self.assertFalse(self.consumer.ready)
        self.assertFalse(self.consumer.busy)
        self.assertFalse(
            self.consumer.retry_pending
        )

        self.assertEqual(
            self.consumer._watch.processId(),
            0,
        )

        self.fixture.publish(
            b"Publication after shutdown",
            "text/plain",
        )

        self.pause(150)

        self.assertEqual(
            len(self.fixture.reader.pending()),
            1,
        )

        self.assertEqual(self.count(), 0)


if __name__ == "__main__":
    unittest.main()
