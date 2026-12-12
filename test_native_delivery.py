import hashlib
import json
import os
import subprocess
import tempfile
import unittest

from pathlib import Path
from unittest.mock import Mock, patch

from clipboard_payload import (
    ClipboardObservation,
    ClipboardPayload,
)

from jarri_clipboard_register import (
    JarriClipboardRegister,
)

from native_observation import (
    NativeObservation,
    NativeObservationReader,
)

from native_delivery import NativeDelivery


IDENTITY = "a" * 32
CONTENT = b"Native delivery fixture\n"
DIGEST = hashlib.sha256(CONTENT).hexdigest()


def fixture():
    return NativeObservation(
        publication_id=IDENTITY,
        representation_mime_type="text/plain",
        representation_sha256=DIGEST,
        observation=ClipboardObservation(
            payload=ClipboardPayload(
                kind="text",
                size_bytes=len(CONTENT),
                size_label=f"{len(CONTENT)} bytes",
                mime_type="text/plain",
                text=CONTENT.decode(),
            ),
            content_bytes=CONTENT,
        ),
    )


def valid_receipt():
    return {
        "publication_id": IDENTITY,
        "content_sha256": DIGEST,
        "byte_count": len(CONTENT),
        "observation_id": 42,
        "publication_replayed": False,
        "publication_provenance": {
            "representation_mime_type": "text/plain",
            "publication_sequence": None,
            "published_unix_seconds": None,
            "published_nanoseconds": None,
        },
    }


class NativeReceiptTests(unittest.TestCase):
    def setUp(self):
        self.register = JarriClipboardRegister()

    def result(self, receipt):
        return {
            "ok": True,
            "stdout": json.dumps(receipt),
        }

    def test_valid_receipt_accepted(self):
        with patch.object(
            self.register,
            "_record",
            return_value=self.result(
                valid_receipt()
            ),
        ) as record:
            result = self.register.record_native(
                fixture()
            )

        self.assertTrue(result["ok"])

        self.assertEqual(
            record.call_args.kwargs[
                "publication_id"
            ],
            IDENTITY,
        )

    def test_invalid_receipts_rejected(self):
        cases = {
            "publication_id": "b" * 32,
            "content_sha256": "0" * 64,
            "byte_count": len(CONTENT) + 1,
            "observation_id": 0,
            "publication_replayed": None,
        }

        for field, value in cases.items():
            with self.subTest(field=field):
                receipt = valid_receipt()
                receipt[field] = value

                with patch.object(
                    self.register,
                    "_record",
                    return_value=self.result(
                        receipt
                    ),
                ):
                    result = (
                        self.register.record_native(
                            fixture()
                        )
                    )

                self.assertFalse(result["ok"])

    def test_invalid_json_rejected(self):
        with patch.object(
            self.register,
            "_record",
            return_value={
                "ok": True,
                "stdout": "not JSON",
            },
        ):
            result = self.register.record_native(
                fixture()
            )

        self.assertFalse(result["ok"])

    def test_ingestion_failure_preserved(self):
        with patch.object(
            self.register,
            "_record",
            return_value={
                "ok": False,
                "error": "synthetic_failure",
            },
        ):
            result = self.register.record_native(
                fixture()
            )

        self.assertFalse(result["ok"])

        self.assertEqual(
            result["error"],
            "synthetic_failure",
        )


class NativeCoordinatorTests(unittest.TestCase):
    def setUp(self):
        self.reader = Mock()
        self.reader.read.return_value = fixture()

        self.register = Mock()

        self.register.record_native.return_value = {
            "ok": True,
            "receipt": valid_receipt(),
        }

        self.delivery = NativeDelivery(
            self.reader,
            self.register,
        )

    def test_success_acknowledges(self):
        result = self.delivery.deliver(
            IDENTITY
        )

        self.assertTrue(result.delivered)
        self.assertTrue(result.acknowledged)

        self.reader.acknowledge.assert_called_once_with(
            IDENTITY
        )

    def test_failed_acquisition_not_acknowledged(self):
        self.reader.read.side_effect = ValueError(
            "synthetic integrity failure"
        )

        result = self.delivery.deliver(
            IDENTITY
        )

        self.assertFalse(result.delivered)

        self.register.record_native.assert_not_called()
        self.reader.acknowledge.assert_not_called()

    def test_failed_ingestion_not_acknowledged(self):
        self.register.record_native.return_value = {
            "ok": False,
            "error": "synthetic ingestion failure",
        }

        result = self.delivery.deliver(
            IDENTITY
        )

        self.assertFalse(result.delivered)
        self.reader.acknowledge.assert_not_called()

    def test_acknowledgement_failure_reported_separately(self):
        self.reader.acknowledge.side_effect = OSError(
            "synthetic acknowledgement failure"
        )

        result = self.delivery.deliver(
            IDENTITY
        )

        self.assertTrue(result.delivered)
        self.assertFalse(result.acknowledged)
        self.assertEqual(
            result.receipt,
            valid_receipt(),
        )

    def test_one_failed_delivery_does_not_stop_drain(self):
        second = "b" * 32

        self.reader.pending.return_value = [
            IDENTITY,
            second,
        ]

        self.reader.read.side_effect = [
            ValueError("synthetic failure"),
            fixture(),
        ]

        results = self.delivery.drain()

        self.assertEqual(len(results), 2)
        self.assertFalse(results[0].delivered)
        self.assertTrue(results[1].acknowledged)

        self.reader.acknowledge.assert_called_once_with(
            second
        )


BINARY = os.environ.get(
    "CATCOPY_TEST_NATIVE_BINARY"
)

REGISTER = os.environ.get(
    "CATCOPY_TEST_REGISTER"
)


@unittest.skipUnless(
    BINARY and REGISTER,
    "Actual native and Register candidates required",
)
class NativeDeliveryIntegrationTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)

        self.root = Path(
            self.directory.name
        )

        self.store = self.root / "store"
        self.store.mkdir(mode=0o700)

        self.register_root = self.root / "register"
        self.register_root.mkdir(mode=0o700)

        policy = self.store / ".observation-policy"
        policy.write_text("CCOR1 67108864 128\n")
        policy.chmod(0o600)

        environment = patch.dict(
            os.environ,
            {
                "JARRI_CLIPBOARD_REGISTER_ROOT":
                    str(self.register_root),
            },
        )

        environment.start()
        self.addCleanup(environment.stop)

        self.reader = NativeObservationReader(
            BINARY,
            self.store,
        )

        self.register = JarriClipboardRegister(
            REGISTER
        )

        self.delivery = NativeDelivery(
            self.reader,
            self.register,
        )

    def native(self, *arguments, data=b""):
        return subprocess.run(
            [
                BINARY,
                *arguments,
                "--store",
                str(self.store),
            ],
            input=data,
            capture_output=True,
            timeout=10,
            check=True,
        ).stdout

    def publish(self, content, media):
        self.native(
            "--copy",
            "--mime",
            media,
            data=content,
        )

        return json.loads(
            self.native("--inspect")
        )["id"]

    def payload(self, observation_id):
        return subprocess.run(
            [
                REGISTER,
                "payload",
                str(observation_id),
            ],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            check=True,
            timeout=10,
        ).stdout

    def test_exact_multimedia_ingestion(self):
        from PyQt6.QtCore import (
            QByteArray,
            QBuffer,
            QIODevice,
        )
        from PyQt6.QtGui import QImage

        import io
        import wave

        image = QImage(
            16,
            12,
            QImage.Format.Format_RGB32,
        )

        image.fill(0xff2468ac)

        encoded = QByteArray()
        buffer = QBuffer(encoded)

        buffer.open(
            QIODevice.OpenModeFlag.WriteOnly
        )

        self.assertTrue(
            image.save(buffer, "PNG")
        )

        buffer.close()

        audio = io.BytesIO()

        with wave.open(audio, "wb") as stream:
            stream.setnchannels(1)
            stream.setsampwidth(2)
            stream.setframerate(8000)
            stream.writeframes(
                b"\x00\x00" * 64
            )

        expected = {}

        for content, media in (
            (
                b"Native text fixture\n",
                "text/plain",
            ),
            (
                b'{"value":42}\n',
                "application/json",
            ),
            (
                b"\x00\xff\x80\x01",
                "application/octet-stream",
            ),
            (
                b"file:///tmp/fixture%20file.bin\r\n",
                "text/uri-list",
            ),
            (
                bytes(encoded),
                "image/png",
            ),
            (
                audio.getvalue(),
                "audio/wav",
            ),
            (
                b"",
                "application/x-test-binary",
            ),
        ):
            identity = self.publish(
                content,
                media,
            )

            expected[identity] = content

        self.native("--clear")

        results = self.delivery.drain()

        self.assertEqual(
            len(results),
            len(expected),
        )

        for result in results:
            self.assertTrue(
                result.acknowledged,
                result,
            )

            self.assertEqual(
                self.payload(
                    result.receipt[
                        "observation_id"
                    ]
                ),
                expected[
                    result.publication_id
                ],
            )

        self.assertEqual(
            self.reader.pending(),
            [],
        )

    def test_retry_after_failed_acknowledgement(self):
        identity = self.publish(
            b"Replay acceptance fixture",
            "text/plain",
        )

        with patch.object(
            self.reader,
            "acknowledge",
            side_effect=OSError(
                "synthetic acknowledgement failure"
            ),
        ):
            first = self.delivery.deliver(
                identity
            )

        self.assertTrue(first.delivered)
        self.assertFalse(first.acknowledged)

        self.assertIn(
            identity,
            self.reader.pending(),
        )

        second = self.delivery.deliver(
            identity
        )

        self.assertTrue(
            second.acknowledged,
            second,
        )

        self.assertTrue(
            second.receipt[
                "publication_replayed"
            ]
        )

        self.assertEqual(
            first.receipt["observation_id"],
            second.receipt["observation_id"],
        )

        self.assertEqual(
            self.reader.pending(),
            [],
        )


if __name__ == "__main__":
    unittest.main()
