"""Native publication chronology and Register acceptance."""

import json
import os
import unittest

from dataclasses import replace
from unittest.mock import patch

from native_observation import (
    PublicationChronology,
    decode_chronology,
)

from jarri_clipboard_register import (
    JarriClipboardRegister,
)

import test_native_delivery as delivery_tests


class ChronologyValidationTests(unittest.TestCase):
    def metadata(self):
        return {
            "publication_sequence": 42,
            "published_unix_seconds": 1_700_000_000,
            "published_nanoseconds": 123_456_789,
        }

    def test_exact_native_chronology(self):
        chronology = decode_chronology(
            self.metadata()
        )

        self.assertEqual(
            chronology.sequence,
            42,
        )

        self.assertEqual(
            chronology.nanoseconds,
            123_456_789,
        )

        self.assertEqual(
            chronology.observed_at_utc(),
            "2023-11-14T22:13:20.123456Z",
        )

    def test_legacy_chronology_absence(self):
        self.assertIsNone(
            decode_chronology({})
        )

    def test_incomplete_chronology_rejected(self):
        for key in self.metadata():
            with self.subTest(key=key):
                metadata = self.metadata()
                del metadata[key]

                with self.assertRaises(ValueError):
                    decode_chronology(metadata)

    def test_invalid_chronology_rejected(self):
        for field, value in (
            ("publication_sequence", 0),
            ("publication_sequence", True),
            ("publication_sequence", -1),
            ("publication_sequence", "42"),
            ("published_unix_seconds", -1),
            ("published_nanoseconds", -1),
            ("published_nanoseconds", 1_000_000_000),
            ("published_nanoseconds", 0.5),
        ):
            with self.subTest(
                field=field,
                value=value,
            ):
                metadata = self.metadata()
                metadata[field] = value

                with self.assertRaises(ValueError):
                    decode_chronology(metadata)

    def test_original_time_forwarded(self):
        chronology = decode_chronology(
            self.metadata()
        )

        native = replace(
            delivery_tests.fixture(),
            chronology=chronology,
        )

        receipt = delivery_tests.valid_receipt()

        receipt["publication_provenance"] = {
            "representation_mime_type": "text/plain",
            "publication_sequence": 42,
            "published_unix_seconds": 1_700_000_000,
            "published_nanoseconds": 123_456_789,
        }
        receipt["observed_at_utc"] = (
            chronology.observed_at_utc()
        )

        register = JarriClipboardRegister()

        with patch.object(
            register,
            "_record",
            return_value={
                "ok": True,
                "stdout": json.dumps(receipt),
            },
        ) as record:
            result = register.record_native(native)

        self.assertTrue(result["ok"])

        self.assertEqual(
            record.call_args.kwargs[
                "observed_at_utc"
            ],
            chronology.observed_at_utc(),
        )

    def test_wrong_receipt_time_rejected(self):
        chronology = decode_chronology(
            self.metadata()
        )

        native = replace(
            delivery_tests.fixture(),
            chronology=chronology,
        )

        receipt = delivery_tests.valid_receipt()

        receipt["publication_provenance"] = {
            "representation_mime_type": "text/plain",
            "publication_sequence": 42,
            "published_unix_seconds": 1_700_000_000,
            "published_nanoseconds": 123_456_789,
        }
        receipt["observed_at_utc"] = (
            "2026-01-01T00:00:00.000000Z"
        )

        register = JarriClipboardRegister()

        with patch.object(
            register,
            "_record",
            return_value={
                "ok": True,
                "stdout": json.dumps(receipt),
            },
        ):
            result = register.record_native(native)

        self.assertFalse(result["ok"])


@unittest.skipUnless(
    os.environ.get("CATCOPY_TEST_NATIVE_BINARY")
    and os.environ.get("CATCOPY_TEST_REGISTER"),
    "Actual native and Register candidates required",
)
class ChronologyIntegrationTests(unittest.TestCase):
    def setUp(self):
        # Reuse the established isolated storage
        # and actual component integration fixture.
        self.fixture = (
            delivery_tests.NativeDeliveryIntegrationTests(
                "test_exact_multimedia_ingestion"
            )
        )

        self.addCleanup(
            self.fixture.doCleanups
        )

        self.fixture.setUp()

    def test_delayed_ordered_delivery(self):
        import time

        identities = []
        timestamps = []

        for index in range(16):
            identity = self.fixture.publish(
                f"Chronology fixture {index}".encode(),
                "text/plain",
            )

            observation = (
                self.fixture.reader.read(identity)
            )

            chronology = observation.chronology

            self.assertIsInstance(
                chronology,
                PublicationChronology,
            )

            self.assertEqual(
                chronology.sequence,
                index + 1,
            )

            identities.append(identity)
            timestamps.append(
                chronology.observed_at_utc()
            )

        self.assertEqual(
            self.fixture.reader.pending(),
            identities,
        )

        # Separate publication time from actual
        # ingestion time by a deliberate test delay.
        time.sleep(0.25)

        results = (
            self.fixture.delivery.drain()
        )

        self.assertEqual(
            [
                result.publication_id
                for result in results
            ],
            identities,
        )

        observation_ids = []

        for result, timestamp in zip(
            results,
            timestamps,
            strict=True,
        ):
            self.assertTrue(
                result.acknowledged,
                result,
            )

            self.assertEqual(
                result.receipt["observed_at_utc"],
                timestamp,
            )

            observation_ids.append(
                result.receipt["observation_id"]
            )

        self.assertEqual(
            observation_ids,
            sorted(observation_ids),
        )

        self.assertEqual(
            self.fixture.reader.pending(),
            [],
        )

    def test_original_time_survives_replay(self):
        identity = self.fixture.publish(
            b"Chronology replay fixture",
            "text/plain",
        )

        original = self.fixture.reader.read(
            identity
        ).chronology.observed_at_utc()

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
            first.receipt["observed_at_utc"],
            original,
        )

        self.assertEqual(
            second.receipt["observed_at_utc"],
            original,
        )

        self.assertEqual(
            first.receipt["observation_id"],
            second.receipt["observation_id"],
        )


if __name__ == "__main__":
    unittest.main()
