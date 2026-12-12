from __future__ import annotations

import hashlib
import json
import queue
import subprocess
import threading
import time
import traceback
from pathlib import Path

from clipboard_diagnostics import ClipboardDiagnostics


REGISTER = Path(
    "/opt/jarri/tools/clipboard-register/clipboard_register.py"
)


class JarriClipboardRegister:
    def __init__(self, register_path=REGISTER):
        self.register_path = Path(register_path)

    def record(self, observation):
        try:
            return self._record(observation)
        except Exception:
            print(
                "ClipboardBytes Jarri Clipboard Register write failed:",
                flush=True,
            )
            traceback.print_exc()
            return {
                "ok": False,
                "error": "clipboard_register_exception",
            }

    def record_native(self, native):
        """Ingest verified native content and validate its receipt.

        This method does not acknowledge CatCopy. The delivery
        coordinator owns that separate transaction boundary.
        """
        try:
            content = native.observation.content_bytes

            if content is None:
                raise ValueError("Missing native observation bytes")

            digest = hashlib.sha256(content).hexdigest()

            if digest != native.representation_sha256:
                raise ValueError("Native observation digest mismatch")

            from native_observation import validate_identity

            identity = validate_identity(
                native.publication_id
            )

            chronology = native.chronology

            observed_at = (
                chronology.observed_at_utc()
                if chronology is not None
                else None
            )

            provenance = native.provenance()

            result = self._record(
                native.observation,
                publication_id=identity,
                observed_at_utc=observed_at,
                publication_provenance=provenance,
            )

            if not result.get("ok"):
                return result

            receipt = json.loads(result["stdout"])

            if receipt.get("publication_id") != identity:
                raise ValueError("Register receipt identity mismatch")

            if receipt.get("content_sha256") != digest:
                raise ValueError("Register receipt digest mismatch")

            if receipt.get("byte_count") != len(content):
                raise ValueError("Register receipt length mismatch")

            observation_id = receipt.get("observation_id")

            if (
                type(observation_id) is not int
                or observation_id <= 0
            ):
                raise ValueError("Invalid Register observation identity")

            if (
                observed_at is not None
                and receipt.get("observed_at_utc") != observed_at
            ):
                raise ValueError(
                    "Register receipt publication time mismatch"
                )

            committed = receipt.get(
                "publication_provenance"
            )

            if (
                not isinstance(committed, dict)
                or committed.keys() != provenance.keys()
                or any(
                    type(committed[key]) is not type(value)
                    or committed[key] != value
                    for key, value in provenance.items()
                )
            ):
                raise ValueError(
                    "Register receipt publication provenance mismatch"
                )

            if type(receipt.get("publication_replayed")) is not bool:
                raise ValueError("Invalid Register replay status")

            return {
                "ok": True,
                "receipt": receipt,
            }

        except Exception as error:
            return {
                "ok": False,
                "error": "native_register_delivery_failed",
                "detail": str(error),
            }

    def _record(
        self,
        observation,
        publication_id=None,
        observed_at_utc=None,
        publication_provenance=None,
    ):
        payload = observation.payload
        content = observation.content_bytes

        if content is None:
            return {
                "ok": False,
                "error": "no_stable_payload_bytes",
                "kind": payload.kind,
                "mime_type": payload.mime_type,
            }

        command = [
            str(self.register_path),
            "ingest",
            "--provider",
            "ClipboardBytes",
        ]

        if publication_id is not None:
            command.extend([
                "--publication-id",
                publication_id,
            ])

        if observed_at_utc is not None:
            command.extend([
                "--observed-at-utc",
                observed_at_utc,
            ])

        if publication_provenance is not None:
            for field in (
                "representation_mime_type",
                "publication_sequence",
                "published_unix_seconds",
                "published_nanoseconds",
            ):
                value = publication_provenance[field]

                if value is not None:
                    command.extend([
                        "--" + field.replace("_", "-"),
                        str(value),
                    ])

        if payload.kind:
            command.extend(["--kind", payload.kind])

        if payload.mime_type:
            command.extend(
                ["--mime-type", payload.mime_type]
            )

        if payload.subtype:
            command.extend(["--subtype", payload.subtype])

        if observation.repository_root:
            command.extend(
                ["--repository-root", observation.repository_root]
            )

        if observation.repository_name:
            command.extend(
                ["--repository-name", observation.repository_name]
            )

        process = subprocess.run(
            command,
            input=content,
            capture_output=True,
            timeout=5,
            check=False,
        )

        if process.returncode != 0:
            return {
                "ok": False,
                "error": "clipboard_register_ingest_failed",
                "returncode": process.returncode,
                "stderr": process.stderr.decode(
                    "utf-8",
                    errors="replace",
                ).strip(),
            }

        return {
            "ok": True,
            "stdout": process.stdout.decode(
                "utf-8",
                errors="replace",
            ).strip(),
        }


class OrderedClipboardRegisterWriter:
    """Persist captured observations on one FIFO worker thread."""

    _STOP = object()

    def __init__(self, register, diagnostics=None):
        self.register = register
        self.diagnostics = diagnostics or ClipboardDiagnostics()
        self._queue = queue.Queue()
        self._lock = threading.Lock()
        self._closed = False
        self._thread = threading.Thread(
            target=self._run,
            name="ClipboardBytesRegisterWriter",
            daemon=False,
        )
        self._thread.start()

    def enqueue(self, observation):
        with self._lock:
            if self._closed:
                print(
                    "ClipboardBytes register writer is closed; "
                    "observation was not queued",
                    flush=True,
                )
                return False
            self._queue.put(observation)
            self.diagnostics.record(
                "observation_enqueue",
                sequence=observation.diagnostic_sequence,
                payload_kind=observation.payload.kind,
                payload_sha256=(
                    hashlib.sha256(
                        observation.content_bytes
                    ).hexdigest()
                    if observation.content_bytes is not None
                    else None
                ),
                queue_depth=self._queue.qsize(),
            )
            return True

    def close(self):
        with self._lock:
            if not self._closed:
                self._closed = True
                self._queue.put(self._STOP)
        self._thread.join()

    def _run(self):
        while True:
            observation = self._queue.get()
            try:
                if observation is self._STOP:
                    return
                write_started_ns = time.monotonic_ns()
                result = self.register.record(observation)
                fields = {
                    "sequence": observation.diagnostic_sequence,
                    "write_duration_ns": time.monotonic_ns() - write_started_ns,
                    "write_ok": bool(result and result.get("ok")),
                }
                if result:
                    fields["error"] = result.get("error")
                    stdout = result.get("stdout")
                    if stdout:
                        try:
                            register_result = json.loads(stdout)
                            fields["observation_id"] = register_result.get(
                                "observation_id"
                            )
                            fields["content_sha256"] = register_result.get(
                                "content_sha256"
                            )
                        except (TypeError, ValueError):
                            pass
                self.diagnostics.record("register_write_complete", **fields)
                if not result or not result.get("ok"):
                    print(
                        "ClipboardBytes register write failed: "
                        f"{result!r}",
                        flush=True,
                    )
            except Exception:
                print(
                    "ClipboardBytes register writer failed:",
                    flush=True,
                )
                traceback.print_exc()
            finally:
                self._queue.task_done()
