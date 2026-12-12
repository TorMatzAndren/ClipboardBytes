# Native CatCopy observation reader

NativeObservationReader acquires retained user
clipboard publications using the CatCopy native CLI.

Publication identity, representation length and
SHA-256 are validated before classification.

Existing ClipboardPayloadReader classification is
reused through an immutable-content Qt-compatible
clipboard view.

Classification prioritizes image, URI list, audio
and plain text, consistent with the existing reader.

When no preferred representation is available,
the native default representation is selected.

Semantic classification metadata and original MIME
representation identity are kept distinct.

The historical payload remains the exact verified
native representation bytes.

In particular, URI-list line endings and encoding
are not replaced with normalized URL strings.

Unknown binary observations preserve original
bytes and obtain an exact representation length.

Reading does not implicitly acknowledge delivery.

Acknowledgement is a separate explicit operation.
The eventual production consumer must validate a
matching successful Register receipt first.

## Scope and limitations

The current reader selects one representative
payload for existing Register schema compatibility.
It does not archive every bundle representation.

All available native MIME declarations remain
visible in classification metadata.

Payload acquisition currently buffers the selected
representation in memory, consistent with the
existing ClipboardBytes observation interface.

Image decoding uses Qt. Representation byte
integrity does not establish image format validity.

Observation time currently reflects classification
time, not original native publication time.

Production application lifecycle and existing
graphical Register writer remain unchanged.

Event-driven delivery, chronological metadata,
Register receipt integration and migration remain
separate implementation requirements.
