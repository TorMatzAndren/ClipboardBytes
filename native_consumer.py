"""Event-driven native history delivery owned by ClipboardBytes."""

from __future__ import annotations

import threading

from PyQt6.QtCore import (
    QObject,
    QProcess,
    QTimer,
    pyqtSignal,
)


class NativeConsumer(QObject):
    """Own one native subscription and serialized delivery worker.

    All scheduler and QProcess state belongs to the Qt thread.
    Native classification and Register ingestion occur on
    a worker thread.

    The pending namespace, not notification count, determines
    the observations requiring delivery.
    """

    delivered = pyqtSignal(object)
    fault = pyqtSignal(str)

    _completed = pyqtSignal(object, object)

    def __init__(
        self,
        delivery,
        parent=None,
        retry_initial_ms=250,
        retry_maximum_ms=30_000,
    ):
        super().__init__(parent)

        if not (
            0 < retry_initial_ms <= retry_maximum_ms
        ):
            raise ValueError("Invalid retry interval")

        self.delivery = delivery

        self._initial_delay = retry_initial_ms
        self._maximum_delay = retry_maximum_ms

        self._delivery_delay = retry_initial_ms
        self._watch_delay = retry_initial_ms

        self._closed = False
        self._started = False
        self._ready = False
        self._dirty = False
        self._busy = False

        self._worker = None
        self._stop = threading.Event()

        self._buffer = bytearray()

        self._watch = QProcess(self)

        self._watch.readyReadStandardOutput.connect(
            self._read_events
        )

        self._watch.readyReadStandardError.connect(
            self._read_errors
        )

        self._watch.finished.connect(
            self._watch_finished
        )

        self._watch.errorOccurred.connect(
            self._watch_error
        )

        self._retry = QTimer(self)
        self._retry.setSingleShot(True)
        self._retry.timeout.connect(self._retry_delivery)

        self._restart = QTimer(self)
        self._restart.setSingleShot(True)
        self._restart.timeout.connect(self._start_watch)

        self._completed.connect(self._delivery_finished)

    @property
    def ready(self):
        return self._ready

    @property
    def busy(self):
        return self._busy

    @property
    def retry_pending(self):
        return (
            self._retry.isActive()
            or self._restart.isActive()
        )

    def start(self):
        if self._closed:
            raise RuntimeError("Consumer is closed")

        if self._started:
            return

        self._started = True

        self._start_watch()

    def _start_watch(self):
        if self._closed:
            return

        if (
            self._watch.state()
            != QProcess.ProcessState.NotRunning
        ):
            return

        self._ready = False
        self._buffer.clear()

        reader = self.delivery.reader

        arguments = ["--watch-owned"]

        if reader.store is not None:
            arguments.extend([
                "--store",
                str(reader.store),
            ])

        self._watch.setProgram(
            str(reader.executable)
        )

        self._watch.setArguments(arguments)

        self._watch.setStandardInputFile(
            QProcess.nullDevice()
        )

        self._watch.start()

    def _read_events(self):
        data = bytes(
            self._watch.readAllStandardOutput()
        )

        if self._closed:
            return

        self._buffer.extend(data)

        while b"\n" in self._buffer:
            line, _, remaining = (
                self._buffer.partition(b"\n")
            )

            self._buffer = bytearray(remaining)

            if line == b"ready":
                self._ready = True

                self._watch_delay = (
                    self._initial_delay
                )

                # The initial drain happens only after
                # native subscription is established.
                self._request_drain()

            elif line in (
                b"changed",
                b"cleared",
                b"resync",
            ):
                if self._ready:
                    self._request_drain()

            elif line == b"invalidated":
                self._ready = False

                self._watch.kill()

            else:
                self.fault.emit(
                    "Unexpected native watch notification"
                )

                self._ready = False
                self._watch.kill()
                return

        # The watch protocol consists of short lines.
        # Do not accumulate an unbounded invalid record.
        if len(self._buffer) > 256:
            self._buffer.clear()
            self._ready = False

            self.fault.emit(
                "Invalid native watch record"
            )

            self._watch.kill()

    def _read_errors(self):
        # Always drain stderr so a child cannot block
        # on an unconsumed diagnostic pipe.
        data = bytes(
            self._watch.readAllStandardError()
        )

        if data and not self._closed:
            self.fault.emit(
                "Native watch diagnostic"
            )

    def _watch_error(self, error):
        if self._closed:
            return

        self._ready = False

        self.fault.emit(
            f"Native watch error: {error.name}"
        )

        self._schedule_restart()

    def _watch_finished(self, code, status):
        if self._closed:
            return

        self._ready = False

        self.fault.emit(
            f"Native watch stopped: {code}"
        )

        self._schedule_restart()

    def _schedule_restart(self):
        if (
            self._closed
            or self._restart.isActive()
        ):
            return

        self._restart.start(self._watch_delay)

        self._watch_delay = min(
            self._watch_delay * 2,
            self._maximum_delay,
        )

    def _request_drain(self):
        self._dirty = True

        self._maybe_drain()

    def _maybe_drain(self):
        if (
            self._closed
            or not self._ready
            or self._busy
            or not self._dirty
            or self._retry.isActive()
        ):
            return

        self._dirty = False
        self._busy = True

        self._worker = threading.Thread(
            target=self._run_delivery,
            name="ClipboardBytesNativeDelivery",
            daemon=False,
        )

        self._worker.start()

    def _run_delivery(self):
        results = []
        error = None

        try:
            # One namespace snapshot per drain.
            for identity in self.delivery.reader.pending():
                if self._stop.is_set():
                    break

                results.append(
                    self.delivery.deliver(identity)
                )

        except Exception as failure:
            # Do not include captured clipboard content
            # or arbitrary exception data in diagnostics.
            error = type(failure).__name__

        self._completed.emit(results, error)

    def _delivery_finished(self, results, error):
        worker = self._worker

        if worker is not None:
            worker.join()

        self._worker = None
        self._busy = False

        if self._closed:
            return

        failed = error is not None

        for result in results:
            if not result.acknowledged:
                failed = True

            self.delivered.emit(result)

        if failed:
            self.fault.emit(
                "Native observation delivery incomplete"
            )

            self._dirty = True

            self._retry.start(
                self._delivery_delay
            )

            self._delivery_delay = min(
                self._delivery_delay * 2,
                self._maximum_delay,
            )

        else:
            self._delivery_delay = (
                self._initial_delay
            )

            # Publications received while delivering
            # invalidate the previous pending snapshot.
            self._maybe_drain()

    def _retry_delivery(self):
        self._maybe_drain()

    def close(self):
        """Stop accepting events and finish current delivery.

        Unstarted observations remain retained for the
        next consumer. A current transaction is allowed
        to finish with its ordinary subprocess timeouts.
        """
        if self._closed:
            return

        self._closed = True
        self._ready = False

        self._stop.set()

        self._retry.stop()
        self._restart.stop()

        if (
            self._watch.state()
            != QProcess.ProcessState.NotRunning
        ):
            self._watch.terminate()

            if not self._watch.waitForFinished(1000):
                self._watch.kill()
                self._watch.waitForFinished(1000)

        if self._worker is not None:
            self._worker.join()
            self._worker = None

        self._busy = False
