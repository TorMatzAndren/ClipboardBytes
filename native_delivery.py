"""Native clipboard delivery through canonical Jarri Register.

The coordinator is independent of the Qt event loop.

Delivery is at-least-once. Register publication receipts
make repeated canonical ingestion idempotent.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class DeliveryResult:
    publication_id: str
    delivered: bool
    acknowledged: bool
    receipt: dict | None = None
    error: str | None = None


class NativeDelivery:
    def __init__(self, reader, register):
        self.reader = reader
        self.register = register

    def deliver(self, identity):
        try:
            native = self.reader.read(identity)
        except Exception as error:
            return DeliveryResult(
                publication_id=identity,
                delivered=False,
                acknowledged=False,
                error=f"acquisition: {error}",
            )

        try:
            result = self.register.record_native(native)

            if not result.get("ok"):
                return DeliveryResult(
                    publication_id=identity,
                    delivered=False,
                    acknowledged=False,
                    error=result.get(
                        "error",
                        "register_ingestion_failed",
                    ),
                )

            receipt = result["receipt"]

        except Exception as error:
            return DeliveryResult(
                publication_id=identity,
                delivered=False,
                acknowledged=False,
                error=f"ingestion: {error}",
            )

        try:
            self.reader.acknowledge(identity)

        except Exception as error:
            return DeliveryResult(
                publication_id=identity,
                delivered=True,
                acknowledged=False,
                receipt=receipt,
                error=f"acknowledgement: {error}",
            )

        return DeliveryResult(
            publication_id=identity,
            delivered=True,
            acknowledged=True,
            receipt=receipt,
        )

    def drain(self):
        """Attempt one snapshot of pending observations.

        Failures remain pending. No immediate retry loop
        is introduced. One failed delivery does not prevent
        other independently retained observations from
        being attempted.

        Sequenced native observations are enumerated in
        publication order. Legacy observations without
        chronology retain deterministic identity order.
        """
        return [
            self.deliver(identity)
            for identity in self.reader.pending()
        ]
