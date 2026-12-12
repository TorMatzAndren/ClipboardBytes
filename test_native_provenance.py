"""End-to-end native publication provenance acceptance."""

import json
import os
import subprocess
import unittest

from dataclasses import replace
from unittest.mock import patch, Mock

from native_observation import PublicationChronology
from native_delivery import NativeDelivery
from jarri_clipboard_register import JarriClipboardRegister

import test_native_delivery as fixtures


class NativeProvenanceTests(unittest.TestCase):
    def setUp(self):
        self.native = replace(
            fixtures.fixture(),
            chronology=PublicationChronology(
                sequence=42,
                unix_seconds=1_700_000_000,
                nanoseconds=123_456_789,
            ),
        )

        self.expected = {
            "representation_mime_type": "text/plain",
            "publication_sequence": 42,
            "published_unix_seconds": 1_700_000_000,
            "published_nanoseconds": 123_456_789,
        }

        self.receipt = fixtures.valid_receipt()

        self.receipt["observed_at_utc"] = (
            "2023-11-14T22:13:20.123456Z"
        )

        self.receipt["publication_provenance"] = (
            self.expected.copy()
        )

        self.register = JarriClipboardRegister()

    def record(self, receipt):
        with patch.object(
            self.register,
            "_record",
            return_value={
                "ok": True,
                "stdout": json.dumps(receipt),
            },
        ) as record:
            result = self.register.record_native(
                self.native
            )

        return result, record

    def test_exact_native_provenance_forwarded(self):
        result, record = self.record(self.receipt)

        self.assertTrue(result["ok"], result)

        self.assertEqual(
            record.call_args.kwargs[
                "publication_provenance"
            ],
            self.expected,
        )

    def test_missing_provenance_rejected(self):
        del self.receipt["publication_provenance"]

        result, _ = self.record(self.receipt)

        self.assertFalse(result["ok"])

    def test_incomplete_provenance_rejected(self):
        for field in self.expected:
            with self.subTest(field=field):
                provenance = self.expected.copy()
                del provenance[field]

                self.receipt[
                    "publication_provenance"
                ] = provenance

                result, _ = self.record(self.receipt)

                self.assertFalse(result["ok"])

    def test_conflicting_provenance_rejected(self):
        for field, value in (
            (
                "representation_mime_type",
                "application/octet-stream",
            ),
            ("publication_sequence", 43),
            ("published_unix_seconds", 1_700_000_001),
            ("published_nanoseconds", 123_456_788),
            ("publication_sequence", 42.0),
        ):
            with self.subTest(field=field, value=value):
                provenance = self.expected.copy()
                provenance[field] = value

                self.receipt[
                    "publication_provenance"
                ] = provenance

                result, _ = self.record(self.receipt)

                self.assertFalse(result["ok"])

    def test_invalid_provenance_prevents_acknowledgement(self):
        reader = Mock()
        reader.read.return_value = self.native

        self.receipt[
            "publication_provenance"
        ] = None

        delivery = NativeDelivery(
            reader,
            self.register,
        )

        with patch.object(
            self.register,
            "_record",
            return_value={
                "ok": True,
                "stdout": json.dumps(self.receipt),
            },
        ):
            result = delivery.deliver(
                self.native.publication_id
            )

        self.assertFalse(result.delivered)
        self.assertFalse(result.acknowledged)
        reader.acknowledge.assert_not_called()


@unittest.skipUnless(
    os.environ.get("CATCOPY_TEST_NATIVE_BINARY")
    and os.environ.get("CATCOPY_TEST_REGISTER"),
    "Actual native and Register candidates required",
)
class NativeProvenanceIntegrationTests(unittest.TestCase):
    def setUp(self):
        self.fixture = (
            fixtures.NativeDeliveryIntegrationTests(
                "test_exact_multimedia_ingestion"
            )
        )

        self.addCleanup(self.fixture.doCleanups)
        self.fixture.setUp()

    def retrieve_provenance(self, identity):
        return json.loads(
            subprocess.check_output(
                [
                    fixtures.REGISTER,
                    "provenance",
                    identity,
                ],
                timeout=10,
            )
        )

    def test_original_mime_and_chronology_preserved(self):
        content = b'{"value":42}\n'

        identity = self.fixture.publish(
            content,
            "text/plain;charset=utf-8",
        )

        native = self.fixture.reader.read(
            identity
        )

        self.assertEqual(
            native.observation.payload.kind,
            "json",
        )

        self.assertEqual(
            native.observation.payload.mime_type,
            "application/json",
        )

        result = self.fixture.delivery.deliver(
            identity
        )

        self.assertTrue(
            result.acknowledged,
            result,
        )

        expected = native.provenance()

        self.assertEqual(
            result.receipt["publication_provenance"],
            expected,
        )

        self.assertEqual(
            result.receipt["mime_type"],
            "application/json",
        )

        retrieved = self.retrieve_provenance(
            identity
        )

        self.assertEqual(
            retrieved["publication_provenance"],
            expected,
        )

        self.assertEqual(
            self.fixture.payload(
                retrieved["observation_id"]
            ),
            content,
        )

        self.assertEqual(
            self.fixture.reader.pending(),
            [],
        )

    def test_provenance_survives_acknowledgement_failure(self):
        identity = self.fixture.publish(
            b"Provenance replay fixture",
            "text/plain",
        )

        expected = self.fixture.reader.read(
            identity
        ).provenance()

        with patch.object(
            self.fixture.reader,
            "acknowledge",
            side_effect=OSError(
                "Synthetic acknowledgement interruption"
            ),
        ):
            first = self.fixture.delivery.deliver(
                identity
            )

        self.assertTrue(first.delivered)
        self.assertFalse(first.acknowledged)

        second = self.fixture.delivery.deliver(
            identity
        )

        self.assertTrue(
            second.acknowledged,
            second,
        )

        self.assertTrue(
            second.receipt["publication_replayed"]
        )

        self.assertEqual(
            first.receipt["observation_id"],
            second.receipt["observation_id"],
        )

        self.assertEqual(
            second.receipt["publication_provenance"],
            expected,
        )

        self.assertEqual(
            self.retrieve_provenance(
                identity
            )["publication_provenance"],
            expected,
        )

    def test_delayed_retry_preserves_original_ordering_evidence(self):
        earlier = self.fixture.publish(
            b"Earlier publication",
            "text/plain",
        )

        later = self.fixture.publish(
            b"Later publication",
            "text/plain",
        )

        earlier_metadata = self.fixture.reader.read(
            earlier
        ).provenance()

        later_metadata = self.fixture.reader.read(
            later
        ).provenance()

        self.assertLess(
            earlier_metadata["publication_sequence"],
            later_metadata["publication_sequence"],
        )

        # Deliver in reverse order to represent recovery
        # of an earlier observation after a later success.
        second = self.fixture.delivery.deliver(
            later
        )

        first = self.fixture.delivery.deliver(
            earlier
        )

        self.assertTrue(first.acknowledged, first)
        self.assertTrue(second.acknowledged, second)

        self.assertGreater(
            first.receipt["observation_id"],
            second.receipt["observation_id"],
        )

        self.assertEqual(
            self.retrieve_provenance(
                earlier
            )["publication_provenance"],
            earlier_metadata,
        )

        self.assertEqual(
            self.retrieve_provenance(
                later
            )["publication_provenance"],
            later_metadata,
        )

        self.assertEqual(
            self.fixture.reader.pending(),
            [],
        )


if __name__ == "__main__":
    unittest.main()
