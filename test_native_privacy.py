"""Actual publication-to-Register privacy qualification."""

import hashlib
import json
import os
import sqlite3
import subprocess
import sys
import unittest

from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from PyQt6.QtCore import QCoreApplication

from native_consumer import NativeConsumer

import test_native_delivery as fixtures


@unittest.skipUnless(
    fixtures.BINARY and fixtures.REGISTER,
    "Actual native and Register candidates required",
)
class NativePrivacyIntegrationTests(unittest.TestCase):

    def setUp(self):
        self.app = QCoreApplication.instance()

        if self.app is None:
            self.app = QCoreApplication([])

        self.fixture = (
            fixtures.NativeDeliveryIntegrationTests(
                "test_exact_multimedia_ingestion"
            )
        )

        self.addCleanup(
            self.fixture.doCleanups
        )

        self.fixture.setUp()

        self.consumer = NativeConsumer(
            self.fixture.delivery,
            retry_initial_ms=100,
            retry_maximum_ms=800,
        )

        self.addCleanup(
            self.consumer.close
        )

        self.results = []
        self.faults = []
        self.expected = {}
        self.excluded = {}
        self.identities = set()

        self.consumer.delivered.connect(
            self.results.append
        )

        self.consumer.fault.connect(
            self.faults.append
        )

    def wait(self, predicate, timeout_ms=8000):
        from PyQt6.QtCore import (
            QEventLoop,
            QTimer,
        )

        import time

        loop = QEventLoop()
        timer = QTimer()
        timer.setInterval(10)

        deadline = (
            time.monotonic() + timeout_ms / 1000
        )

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
        from PyQt6.QtCore import (
            QEventLoop,
            QTimer,
        )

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

    def metadata(self):
        return json.loads(
            self.fixture.native("--inspect")
        )

    def identity(self):
        return self.metadata()["id"]

    def remember(self, identity, content, private):
        self.assertNotIn(
            identity,
            self.identities,
        )

        self.identities.add(identity)

        destination = (
            self.excluded
            if private
            else self.expected
        )

        destination[identity] = content

        return identity

    def publish(
        self,
        content,
        private=False,
        media="text/plain",
    ):
        arguments = [
            "--copy",
            "--mime",
            media,
        ]

        if private:
            arguments.append("--private")

        self.fixture.native(
            *arguments,
            data=content,
        )

        identity = self.identity()

        self.assertEqual(
            self.fixture.native("--paste"),
            content,
        )

        return self.remember(
            identity,
            content,
            private,
        )

    def database(self):
        return (
            self.fixture.register_root
            / "clipboard_register.sqlite3"
        )

    def audit(self):
        self.wait(
            lambda: (
                self.quiescent()
                and len(self.results)
                    == len(self.expected)
            )
        )

        # A bounded settling interval lets all already
        # queued selection notifications be processed.
        self.pause(200)

        self.assertEqual(
            self.faults,
            [],
        )

        self.assertTrue(
            all(
                result.acknowledged
                for result in self.results
            )
        )

        self.assertEqual(
            self.fixture.reader.pending(),
            [],
        )

        expected_ids = set(self.expected)

        actual_ids = {
            result.publication_id
            for result in self.results
        }

        self.assertEqual(
            actual_ids,
            expected_ids,
        )

        self.assertEqual(
            len(self.results),
            len(expected_ids),
        )

        self.assertTrue(
            actual_ids.isdisjoint(
                self.excluded
            )
        )

        expected_hashes = {
            hashlib.sha256(content).hexdigest()
            for content in self.expected.values()
        }

        private_only_hashes = {
            hashlib.sha256(content).hexdigest()
            for content in self.excluded.values()
        } - expected_hashes

        with closing(
            sqlite3.connect(self.database())
        ) as connection:

            integrity = connection.execute(
                "PRAGMA integrity_check"
            ).fetchall()

            self.assertEqual(
                integrity,
                [("ok",)],
            )

            self.assertEqual(
                connection.execute(
                    "PRAGMA foreign_key_check"
                ).fetchall(),
                [],
            )

            receipts = dict(
                connection.execute(
                    """
                    SELECT publication_id, observation_id
                    FROM publication_receipts
                    """
                )
            )

            self.assertEqual(
                set(receipts),
                expected_ids,
            )

            self.assertTrue(
                set(receipts).isdisjoint(
                    self.excluded
                )
            )

            observations = connection.execute(
                """
                SELECT observation_id, content_sha256
                FROM observations
                """
            ).fetchall()

            self.assertEqual(
                len(observations),
                len(expected_ids),
            )

            objects = connection.execute(
                """
                SELECT content_sha256
                FROM content_objects
                """
            ).fetchall()

            object_hashes = {
                row[0] for row in objects
            }

            self.assertEqual(
                object_hashes,
                expected_hashes,
            )

            self.assertTrue(
                object_hashes.isdisjoint(
                    private_only_hashes
                )
            )

            provenance = {
                row[0]
                for row in connection.execute(
                    """
                    SELECT publication_id
                    FROM publication_provenance
                    """
                )
            }

            self.assertEqual(
                provenance,
                expected_ids,
            )

        for identity, observation_id in receipts.items():
            self.assertEqual(
                self.fixture.payload(
                    observation_id
                ),
                self.expected[identity],
            )

        # Inspect actual stored content objects as well
        # as SQLite's indexed content identities.
        objects_root = (
            self.fixture.register_root
            / "objects"
            / "sha256"
        )

        physical_hashes = {
            hashlib.sha256(
                path.read_bytes()
            ).hexdigest()
            for path in objects_root.rglob("*")
            if path.is_file()
        }

        self.assertEqual(
            physical_hashes,
            expected_hashes,
        )

        self.assertTrue(
            physical_hashes.isdisjoint(
                private_only_hashes
            )
        )

        print(
            "Verified historical observations:",
            len(expected_ids),
            flush=True,
        )

        print(
            "Verified private publication identities:",
            len(self.excluded),
            flush=True,
        )

        print(
            "Verified retained content objects:",
            len(object_hashes),
            flush=True,
        )

        print(
            "PASS: No private-only database or content-object evidence",
            flush=True,
        )

        print(
            "PASS: Exact ordinary historical payloads",
            flush=True,
        )

    def test_native_privacy_through_actual_consumer(self):
        print(
            "===== NATIVE STARTUP BACKLOG =====",
            flush=True,
        )

        self.publish(b"Historical startup fixture 1")

        self.publish(
            b"Private startup fixture 1",
            private=True,
        )

        self.publish(b"Historical startup fixture 2")

        self.publish(
            b"\x00\xffPrivate startup binary",
            private=True,
            media="application/octet-stream",
        )

        self.consumer.start()

        self.audit()

        print(
            "===== LIVE PRIVATE PUBLICATIONS =====",
            flush=True,
        )

        for index in range(12):
            self.publish(
                f"Private live fixture {index}".encode(),
                private=True,
            )

        self.pause(300)

        self.audit()

        print(
            "PASS: Live private publications create no ingestion",
            flush=True,
        )

        print(
            "===== MIXED LIVE PUBLICATIONS =====",
            flush=True,
        )

        for index in range(8):
            self.publish(
                f"Ordinary mixed fixture {index}".encode(),
            )

            self.publish(
                f"Private mixed fixture {index}".encode(),
                private=True,
            )

        self.audit()

        print(
            "===== WATCHER INTERRUPTION =====",
            flush=True,
        )

        previous = (
            self.consumer._watch.processId()
        )

        self.consumer._watch.kill()

        self.wait(
            lambda: bool(self.faults)
        )

        self.faults.clear()

        self.publish(
            b"Private publication during outage",
            private=True,
        )

        self.publish(
            b"Ordinary publication during outage",
        )

        self.wait(
            lambda: (
                self.quiescent()
                and self.consumer._watch.processId()
                    != previous
            )
        )

        self.audit()

        print(
            "PASS: Watcher recovery does not ingest private content",
            flush=True,
        )

        print(
            "===== IDENTICAL DELIBERATE REPUBLICATION =====",
            flush=True,
        )

        identical = b"Publication-scoped privacy fixture"

        self.publish(
            identical,
            private=True,
        )

        self.publish(identical)

        self.audit()

        print(
            "PASS: Deliberate ordinary copy of identical content retained",
            flush=True,
        )

    def test_graphical_privacy_through_actual_consumer(self):
        adapter = os.environ.get(
            "CATCOPY_TEST_X11_BINARY"
        )

        helper = os.environ.get(
            "CATCOPY_TEST_PRIVACY_SOURCE"
        )

        self.assertTrue(adapter)
        self.assertTrue(helper)

        self.assertTrue(
            os.environ.get("DISPLAY")
        )

        environment = os.environ.copy()

        environment["CATCOPY_STORE"] = str(
            self.fixture.store
        )

        log_path = (
            self.fixture.root / "bridge.log"
        )

        log = log_path.open("wb")

        self.addCleanup(log.close)

        bridge = subprocess.Popen(
            [adapter, "--sync"],
            env=environment,
            stdin=subprocess.DEVNULL,
            stdout=log,
            stderr=log,
        )

        def stop(process):
            if process.poll() is None:
                process.terminate()

                try:
                    process.wait(timeout=3)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait(timeout=3)

        self.addCleanup(stop, bridge)

        self.wait(
            lambda: (
                "ready"
                in log_path.read_text(
                    errors="replace"
                ).splitlines()
            )
        )

        self.assertIsNone(bridge.poll())

        def graphical(target):
            result = subprocess.run(
                [
                    "xclip",
                    "-selection", "clipboard",
                    "-target", target,
                    "-out",
                ],
                env=environment,
                capture_output=True,
                timeout=5,
            )

            if result.returncode:
                return None

            return result.stdout

        def start_source(arguments):
            source_log = (
                self.fixture.root
                / f"source-{len(self.identities)}.log"
            ).open("wb")

            self.addCleanup(
                source_log.close
            )

            process = subprocess.Popen(
                arguments,
                env=environment,
                stdin=subprocess.DEVNULL,
                stdout=source_log,
                stderr=source_log,
            )

            self.addCleanup(stop, process)

            return process

        def acquired(previous, content, private):
            self.wait(
                lambda: (
                    self.identity() != previous
                    and self.fixture.native("--paste")
                        == content
                )
            )

            identity = self.identity()

            self.remember(
                identity,
                content,
                private,
            )

            if private:
                current = (
                    self.fixture.store
                    / ".selection-name-clipboard"
                )

                self.assertEqual(
                    os.getxattr(
                        current,
                        "user.jarri.catcopy.history",
                    ),
                    b"exclude",
                )

            return identity

        self.consumer.start()
        self.wait(self.quiescent)

        self.publish(
            b"Graphical historical baseline",
        )

        self.wait(
            lambda: (
                graphical("UTF8_STRING")
                == b"Graphical historical baseline"
            )
        )

        self.audit()

        print(
            "===== NATIVE PRIVATE TO GRAPHICAL =====",
            flush=True,
        )

        content = b"Native private graphical fixture"

        self.publish(
            content,
            private=True,
        )

        self.wait(
            lambda: (
                graphical("UTF8_STRING")
                == content
            )
        )

        self.assertEqual(
            graphical("_JARRI_CATCOPY_PRIVATE"),
            b"exclude",
        )

        self.audit()

        print(
            "===== GRAPHICAL PRIVATE TO NATIVE =====",
            flush=True,
        )

        harness = """
import sys
from PyQt6.QtCore import QByteArray, QMimeData
from PyQt6.QtWidgets import QApplication

app = QApplication([])
mime = QMimeData()
mime.setText(sys.argv[1])
mime.setData(
    "application/x-kde-passwordManagerHint",
    QByteArray(b"secret"),
)
app.clipboard().setMimeData(mime)
raise SystemExit(app.exec())
"""

        content = b"Private external Qt fixture"

        previous = self.identity()

        source = start_source([
            sys.executable,
            "-B",
            "-c",
            harness,
            content.decode(),
        ])

        acquired(
            previous,
            content,
            True,
        )

        self.assertIsNone(source.poll())

        self.audit()

        print(
            "===== UNMARKED MANAGER ACQUISITION =====",
            flush=True,
        )

        previous = self.identity()

        manager = start_source([
            sys.executable,
            "-B",
            helper,
            environment["DISPLAY"],
            "manager",
            content.decode(),
        ])

        acquired(
            previous,
            content,
            True,
        )

        self.assertIsNone(manager.poll())

        self.audit()

        stop(manager)

        print(
            "===== AMBIGUOUS TARGETS FALLBACK =====",
            flush=True,
        )

        previous = self.identity()

        fallback_content = (
            b"Private ambiguous graphical fallback"
        )

        fallback = start_source([
            sys.executable,
            "-B",
            helper,
            environment["DISPLAY"],
            "fallback",
            fallback_content.decode(),
        ])

        acquired(
            previous,
            fallback_content,
            True,
        )

        self.assertIsNone(fallback.poll())

        self.audit()

        print(
            "===== ORDINARY GRAPHICAL REPUBLICATION =====",
            flush=True,
        )

        previous = self.identity()

        ordinary = start_source([
            sys.executable,
            "-B",
            helper,
            environment["DISPLAY"],
            "ordinary",
            fallback_content.decode(),
        ])

        acquired(
            previous,
            fallback_content,
            False,
        )

        self.assertIsNone(ordinary.poll())

        self.audit()

        self.assertIsNone(bridge.poll())

        print(
            "PASS: Complete graphical privacy-to-Register boundary",
            flush=True,
        )


if __name__ == "__main__":
    unittest.main()
