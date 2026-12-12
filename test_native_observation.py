import hashlib
import os
import subprocess
import tempfile
import unittest

from pathlib import Path

from PyQt6.QtCore import QByteArray, QBuffer, QIODevice, QUrl
from PyQt6.QtGui import QImage

from native_observation import (
    NativeObservationReader,
    validate_identity,
    verify_representation,
)


BINARY = os.environ.get(
    "CATCOPY_TEST_NATIVE_BINARY"
)


@unittest.skipUnless(
    BINARY,
    "Native candidate executable required",
)
class NativeObservationTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()

        self.addCleanup(
            self.directory.cleanup
        )

        self.root = Path(
            self.directory.name
        )

        self.store = self.root / "store"
        self.store.mkdir(mode=0o700)

        policy = self.store / ".observation-policy"

        policy.write_text(
            "CCOR1 67108864 128\n"
        )

        policy.chmod(0o600)

        self.reader = NativeObservationReader(
            BINARY,
            self.store,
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

    def publish(self, content, media=None):
        arguments = ["--copy"]

        if media:
            arguments.extend([
                "--mime", media
            ])

        previous = set(
            self.reader.pending()
        )

        self.native(
            *arguments,
            data=content,
        )

        current = set(
            self.reader.pending()
        )

        new = current - previous

        self.assertEqual(len(new), 1)

        return new.pop()

    def assert_exact(
        self,
        native,
        content,
        expected_kind,
    ):
        self.assertEqual(
            native.observation.content_bytes,
            content,
        )

        self.assertEqual(
            native.observation.payload.kind,
            expected_kind,
        )

        self.assertEqual(
            native.representation_sha256,
            hashlib.sha256(
                content
            ).hexdigest(),
        )

    def test_untyped_text(self):
        content = (
            "Native observation — åäö\n"
        ).encode()

        identity = self.publish(content)

        native = self.reader.read(identity)

        self.assert_exact(
            native,
            content,
            "text",
        )

    def test_typed_json(self):
        content = b'{ "fixture": 42 }\n'

        identity = self.publish(
            content,
            "application/json",
        )

        native = self.reader.read(identity)

        self.assert_exact(
            native,
            content,
            "json",
        )

    def test_binary_preserved(self):
        content = b"\xff\x00\x80\x01"

        identity = self.publish(
            content,
            "application/octet-stream",
        )

        native = self.reader.read(identity)

        self.assert_exact(
            native,
            content,
            "unknown",
        )

        self.assertEqual(
            native.observation.payload.size_bytes,
            len(content),
        )

    def test_empty_binary_preserved(self):
        identity = self.publish(
            b"",
            "application/x-test-binary",
        )

        native = self.reader.read(identity)

        self.assert_exact(
            native,
            b"",
            "unknown",
        )

    def test_uri_list_preserves_original_encoding(self):
        artifact = self.root / "fixture file.bin"

        artifact.write_bytes(
            b"file fixture"
        )

        uri = bytes(
            QUrl.fromLocalFile(
                str(artifact)
            ).toEncoded()
        )

        content = uri + b"\r\n"

        identity = self.publish(
            content,
            "text/uri-list",
        )

        native = self.reader.read(identity)

        self.assert_exact(
            native,
            content,
            "files",
        )

        self.assertEqual(
            native.observation.payload.size_bytes,
            artifact.stat().st_size,
        )

        self.assertEqual(
            len(native.observation.payload.urls),
            1,
        )

    def test_image_preserves_original_encoding(self):
        image = QImage(
            17,
            11,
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

        content = bytes(encoded)

        identity = self.publish(
            content,
            "image/png",
        )

        native = self.reader.read(identity)

        self.assert_exact(
            native,
            content,
            "image",
        )

        self.assertIn(
            "17x11",
            native.observation.payload.subtype,
        )

    def test_audio_preserves_original_bytes(self):
        import io
        import wave

        output = io.BytesIO()

        with wave.open(output, "wb") as stream:
            stream.setnchannels(1)
            stream.setsampwidth(2)
            stream.setframerate(8000)
            stream.writeframes(
                b"\x00\x00" * 64
            )

        content = output.getvalue()

        identity = self.publish(
            content,
            "audio/wav",
        )

        native = self.reader.read(identity)

        self.assert_exact(
            native,
            content,
            "audio",
        )

    def test_bundle_prefers_plain_text_for_classification(self):
        plain = self.root / "plain"
        html = self.root / "html"

        content = b"Ordinary native clipboard text"

        plain.write_bytes(content)
        html.write_bytes(
            b"<p>Ordinary native clipboard text</p>"
        )

        self.native(
            "--copy",
            "--representation",
            "text/html",
            str(html),
            "--representation",
            "text/plain",
            str(plain),
        )

        identity, = self.reader.pending()

        native = self.reader.read(identity)

        self.assert_exact(
            native,
            content,
            "text",
        )

        self.assertEqual(
            native.representation_mime_type,
            "text/plain",
        )

        self.assertEqual(
            native.observation.payload.raw_formats,
            ["text/html", "text/plain"],
        )

    def test_read_does_not_acknowledge(self):
        identity = self.publish(
            b"Pending fixture"
        )

        self.reader.read(identity)

        self.assertIn(
            identity,
            self.reader.pending(),
        )

        self.reader.acknowledge(identity)

        self.assertNotIn(
            identity,
            self.reader.pending(),
        )

        self.assertEqual(
            self.native("--paste"),
            b"Pending fixture",
        )


class NativeValidationTests(unittest.TestCase):
    def test_invalid_identity_rejected(self):
        for identity in (
            "../invalid",
            "A" * 32,
            "a" * 31,
            "a" * 33,
        ):
            with self.assertRaises(ValueError):
                validate_identity(identity)

    def test_modified_bytes_rejected(self):
        metadata = {
            "byte_count": 3,
            "sha256": hashlib.sha256(
                b"abc"
            ).hexdigest(),
        }

        with self.assertRaises(ValueError):
            verify_representation(
                b"abd",
                metadata,
            )

    def test_incomplete_bytes_rejected(self):
        metadata = {
            "byte_count": 3,
            "sha256": hashlib.sha256(
                b"abc"
            ).hexdigest(),
        }

        with self.assertRaises(ValueError):
            verify_representation(
                b"ab",
                metadata,
            )


if __name__ == "__main__":
    unittest.main()
