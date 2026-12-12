"""Identity-bound native CatCopy observation acquisition.

Classification reuses ClipboardPayloadReader.

The content selected for historical storage remains
the exact verified native MIME representation.
"""

from __future__ import annotations

import hashlib
import json
import re
import subprocess

from dataclasses import dataclass, replace
from datetime import datetime, timezone
from pathlib import Path

from PyQt6.QtCore import QByteArray, QMimeData
from PyQt6.QtGui import QImage

from clipboard_payload import (
    ClipboardObservation,
    ClipboardPayloadReader,
    human_size,
)


@dataclass(frozen=True)
class PublicationChronology:
    sequence: int
    unix_seconds: int
    nanoseconds: int

    def observed_at_utc(self):
        timestamp = datetime.fromtimestamp(
            self.unix_seconds,
            tz=timezone.utc,
        ).replace(
            microsecond=self.nanoseconds // 1000,
        )

        return timestamp.isoformat(
            timespec="microseconds"
        ).replace("+00:00", "Z")


def decode_chronology(metadata):
    keys = (
        "publication_sequence",
        "published_unix_seconds",
        "published_nanoseconds",
    )

    present = [
        key in metadata
        for key in keys
    ]

    if not any(present):
        return None

    if not all(present):
        raise ValueError(
            "Incomplete native publication chronology"
        )

    sequence, seconds, nanos = (
        metadata[key]
        for key in keys
    )

    if (
        any(
            type(value) is not int
            for value in (sequence, seconds, nanos)
        )
        or not 1 <= sequence <= 2**64 - 1
        or not 0 <= seconds <= 2**64 - 1
        or not 0 <= nanos < 1_000_000_000
    ):
        raise ValueError(
            "Invalid native publication chronology"
        )

    chronology = PublicationChronology(
        sequence=sequence,
        unix_seconds=seconds,
        nanoseconds=nanos,
    )

    # Reject timestamps outside the supported
    # canonical datetime range before ingestion.
    chronology.observed_at_utc()

    return chronology


@dataclass(frozen=True)
class NativeObservation:
    publication_id: str
    representation_mime_type: str
    representation_sha256: str
    observation: ClipboardObservation
    chronology: PublicationChronology | None = None

    def provenance(self):
        chronology = self.chronology

        return {
            "representation_mime_type":
                self.representation_mime_type,
            "publication_sequence":
                chronology.sequence
                if chronology is not None else None,
            "published_unix_seconds":
                chronology.unix_seconds
                if chronology is not None else None,
            "published_nanoseconds":
                chronology.nanoseconds
                if chronology is not None else None,
        }


def validate_identity(identity):
    if not isinstance(identity, str) or not re.fullmatch(
        r"[0-9a-f]{32}", identity
    ):
        raise ValueError("Invalid native publication identity")

    return identity


def verify_representation(content, metadata):
    if len(content) != metadata["byte_count"]:
        raise ValueError("Native representation length mismatch")

    digest = hashlib.sha256(content).hexdigest()

    if digest != metadata["sha256"]:
        raise ValueError("Native representation digest mismatch")

    return digest


def essence(media):
    return media.split(";", 1)[0].strip().lower()


def is_plain_text(media):
    return essence(media) == "text/plain"


def decode_text(content):
    try:
        text = content.decode("utf-8")
    except UnicodeDecodeError:
        return None

    if "\x00" in text:
        return None

    return text


def choose_representation(representations):
    """Preserve the existing classifier's domain priority."""

    for representation in representations:
        if essence(
            representation["mime_type"]
        ).startswith("image/"):
            return representation

    for representation in representations:
        if essence(
            representation["mime_type"]
        ) == "text/uri-list":
            return representation

    for representation in representations:
        if essence(
            representation["mime_type"]
        ).startswith("audio/"):
            return representation

    for representation in representations:
        if is_plain_text(
            representation["mime_type"]
        ):
            return representation

    # Otherwise preserve the native default.
    return representations[0]


class CapturedClipboard:
    """Immutable-content Qt clipboard-compatible view."""

    def __init__(self, content, media):
        self._data = QMimeData()
        self._image = QImage()

        self._data.setData(
            media,
            QByteArray(content),
        )

        media_essence = essence(media)

        if media_essence.startswith("image/"):
            self._image = QImage.fromData(content)

        elif (
            media_essence.startswith("text/")
            and media_essence != "text/uri-list"
        ) or media_essence in (
            "application/octet-stream",
            "application/json",
        ):
            text = decode_text(content)

            if text is not None:
                self._data.setText(text)

    def mimeData(self):
        return self._data

    def image(self):
        return self._image


class NativeObservationReader:
    def __init__(
        self,
        executable,
        store=None,
        timeout=10,
    ):
        self.executable = Path(executable)
        self.store = Path(store) if store else None
        self.timeout = timeout
        self.classifier = ClipboardPayloadReader()

    def _command(self, *arguments):
        command = [
            str(self.executable),
            *arguments,
        ]

        if self.store is not None:
            command.extend([
                "--store",
                str(self.store),
            ])

        process = subprocess.run(
            command,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            timeout=self.timeout,
            check=True,
        )

        return process.stdout

    def pending(self):
        identities = self._command(
            "--pending"
        ).decode("ascii").splitlines()

        return [
            validate_identity(identity)
            for identity in identities
        ]

    def read(self, identity):
        identity = validate_identity(identity)

        metadata = json.loads(
            self._command(
                "--pending-inspect",
                identity,
            )
        )

        if metadata["schema_version"] != 1:
            raise ValueError(
                "Unsupported native metadata version"
            )

        if metadata["id"] != identity:
            raise ValueError(
                "Native publication identity mismatch"
            )

        chronology = decode_chronology(metadata)

        representations = metadata["representations"]

        if not representations:
            raise ValueError(
                "Publication has no representations"
            )

        representation = choose_representation(
            representations
        )

        media = representation["mime_type"]

        content = self._command(
            "--pending-paste",
            identity,
            "--mime",
            media,
        )

        digest = verify_representation(
            content,
            representation,
        )

        observation = self.classifier.read_observation(
            CapturedClipboard(content, media)
        )

        payload = observation.payload

        if payload.kind == "unknown":
            payload = replace(
                payload,
                size_bytes=len(content),
                size_label=human_size(len(content)),
                mime_type=media,
            )

        # Report native available formats, rather than
        # only the synthesized Qt classification view.
        payload = replace(
            payload,
            raw_formats=[
                item["mime_type"]
                for item in representations
            ],
        )

        # In particular, do not replace original
        # URI-list bytes with normalized URL strings.
        observation = replace(
            observation,
            payload=payload,
            content_bytes=content,
        )

        return NativeObservation(
            publication_id=identity,
            representation_mime_type=media,
            representation_sha256=digest,
            observation=observation,
            chronology=chronology,
        )

    def acknowledge(self, identity):
        self._command(
            "--acknowledge",
            validate_identity(identity),
        )
