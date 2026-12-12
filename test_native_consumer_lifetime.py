"""Actual ClipboardBytes forced-parent-death qualification."""

import os
import select
import signal
import subprocess
import sys
import time
import unittest

from pathlib import Path

import test_native_delivery as fixtures


@unittest.skipUnless(
    os.environ.get("CATCOPY_TEST_NATIVE_BINARY")
    and os.environ.get("CATCOPY_TEST_REGISTER"),
    "Actual native and Register candidates required",
)
class NativeConsumerLifetimeTests(unittest.TestCase):
    def setUp(self):
        self.fixture = (
            fixtures.NativeDeliveryIntegrationTests(
                "test_exact_multimedia_ingestion"
            )
        )

        self.addCleanup(self.fixture.doCleanups)
        self.fixture.setUp()

    def test_idle_watcher_exits_after_parent_sigkill(self):
        harness = """
import os
import sys

from PyQt6.QtCore import QCoreApplication, QTimer

from native_consumer import NativeConsumer
from native_delivery import NativeDelivery
from native_observation import NativeObservationReader
from jarri_clipboard_register import JarriClipboardRegister

app = QCoreApplication([])

reader = NativeObservationReader(
    sys.argv[1],
    sys.argv[2],
)

consumer = NativeConsumer(
    NativeDelivery(
        reader,
        JarriClipboardRegister(sys.argv[3]),
    ),
    parent=app,
)

timer = QTimer()
timer.setInterval(10)

def report():
    if consumer.ready and not consumer.busy:
        timer.stop()
        print(
            consumer._watch.processId(),
            flush=True,
        )

timer.timeout.connect(report)
timer.start()
consumer.start()

raise SystemExit(app.exec())
"""

        for iteration in range(4):
            with self.subTest(iteration=iteration):
                process = subprocess.Popen(
                    [
                        sys.executable,
                        "-B",
                        "-c",
                        harness,
                        fixtures.BINARY,
                        str(self.fixture.store),
                        fixtures.REGISTER,
                    ],
                    stdin=subprocess.DEVNULL,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.DEVNULL,
                    start_new_session=True,
                )

                watcher_fd = None

                try:
                    readable, _, _ = select.select(
                        [process.stdout],
                        [],
                        [],
                        5,
                    )

                    self.assertTrue(
                        readable,
                        "Consumer readiness timed out",
                    )

                    pid = int(
                        process.stdout.readline()
                    )

                    # Retain exact process identity.
                    # PID reuse cannot produce a false pass.
                    watcher_fd = os.pidfd_open(pid)

                    self.assertFalse(
                        select.select(
                            [watcher_fd], [], [], 0
                        )[0]
                    )

                    process.kill()
                    process.wait(timeout=3)

                    self.assertEqual(
                        process.returncode,
                        -signal.SIGKILL,
                    )

                    # No publication is made to wake
                    # the watcher after parent death.
                    readable, _, _ = select.select(
                        [watcher_fd],
                        [],
                        [],
                        3,
                    )

                    self.assertTrue(
                        readable,
                        "Idle watcher survived parent death",
                    )

                finally:
                    if process.poll() is None:
                        process.kill()
                        process.wait(timeout=3)

                    if watcher_fd is not None:
                        if not select.select(
                            [watcher_fd], [], [], 0
                        )[0]:
                            signal.pidfd_send_signal(
                                watcher_fd,
                                signal.SIGKILL,
                            )

                        os.close(watcher_fd)

                    process.stdout.close()

        self.assertEqual(
            self.fixture.reader.pending(),
            [],
        )


if __name__ == "__main__":
    unittest.main()
