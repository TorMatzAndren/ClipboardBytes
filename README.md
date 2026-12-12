# ClipboardBytes

**Know what your clipboard contains.**

ClipboardBytes is a Linux clipboard inspector and
developer HUD with deterministic content classification,
exact byte counts, clipboard exports and optional
historical acquisition.

It provides a visible indication that clipboard contents
have changed and identifies the actual captured payload.

ClipboardBytes was originally developed as a Windows
utility and subsequently evolved into a Linux PyQt6
application.

## Release status

ClipboardBytes 0.3.0 is being prepared.

The native historical acquisition implementation has
passed actual production integration with CatCopy 1.0
and Jarri Register.

The currently installed candidate package may still
carry the preceding package version.

## Installation

Install the Debian package using your package manager.

The package installs application sources under
`/opt/clipboardbytes`, an executable launcher under
`/usr/bin` and a desktop application entry.

System requirements include Python 3, PyQt6 and the
declared X11 library dependencies.

The native historical acquisition mode additionally
requires compatible CatCopy and Register executables.

These external components are not bundled into the
ClipboardBytes package.

## Application modes

ClipboardBytes separates graphical presentation from
historical acquisition.

### Presentation only

    clipboardbytes --presentation-only

Inspect the graphical clipboard without starting a
historical acquisition writer.

The packaged desktop launcher uses this mode.

Use it when an independent historical consumer is
already active.

### Native historical acquisition

    clipboardbytes --native-history --headless

Consume retained native CatCopy publications without
initializing a graphical clipboard listener or overlay.

This mode uses QCoreApplication and an application-owned
native watcher.

No graphical session is required for native headless
historical acquisition.

To combine native historical acquisition with the HUD:

    clipboardbytes --native-history

Run only one intended historical consumer for a given
deployment.

### Legacy graphical acquisition

    clipboardbytes

or:

    clipboardbytes --headless

These existing command-line modes preserve their
previous graphical acquisition behavior.

When the legacy external Register is available,
graphical observations may be recorded historically.

Without the external Register, standalone clipboard
inspection remains available.

Legacy headless operation still uses the graphical
clipboard and requires a graphical environment.

Do not run legacy historical acquisition alongside
native historical acquisition.

Presentation-only and native-history flags cannot
be combined.

## Presentation capabilities

ClipboardBytes provides:

- Clipboard byte counts and content classification.
- Image inspection, dimensions and export.
- File and URI-list recognition.
- Programming language and structured-data detection.
- Codex handoff transcript recognition.
- Mixed source-file payload classification.
- Clipboard age and visual update indication.
- Configurable, lockable and cloneable overlay windows.

Classification remains independent of historical
persistence.

Ambiguous content is not assigned a definitive language
classification merely because it contains code-like
fragments.

Existing window configuration is stored under:

    ~/.config/clipboardbytes/state.json

## Native history architecture

The native historical consumer receives selection
notifications from CatCopy.

It enumerates retained pending publication identities,
acquires a representative payload, verifies its exact
byte count and SHA-256, classifies the captured bytes
and submits the observation to the historical authority.

A matching successful canonical receipt is required
before acknowledging the pending publication.

The consumer does not independently create another
persistent history database.

Publication identity, original representation MIME
and available original chronology are preserved
through the compatible Register contract.

Repeated content can create distinct temporal
observations when publication identities differ.

Receipt-based idempotency prevents duplicate committed
observations when delivery is retried.

See [native historical acquisition](docs/native-observation.md) for detailed engineering
records and limitations.

## Configuration

Native history accepts these environment variables:

- CLIPBOARDBYTES_NATIVE_EXECUTABLE
- CLIPBOARDBYTES_NATIVE_REGISTER
- CATCOPY_STORE

The native executable defaults to catcopy-native
resolved through PATH.

The Register executable defaults to the established
Jarri Clipboard Register deployment path.

Explicit executable and store paths must be absolute.

Native mode fails closed when its required executables
are unavailable. It does not silently switch to legacy
graphical acquisition.

CatCopy's retention policy must be configured
separately.

## Privacy and reliability

Native private publications are excluded by the native
retention contract rather than by a global blacklist
of content hashes.

Historical acquisition failures preserve pending
evidence for retry when it remains available.

Healthy native acquisition is event-driven.
It does not periodically enumerate pending publications.

Retry and watcher-recovery timers are used only when
necessary.

The historical consumer owns its native watcher.
The watcher terminates when its output readership
disappears.

Runtime pending evidence is bounded and is not
persistent across reboot.

Clipboard privacy is not access control. Unrelated
graphical applications and clipboard managers may
still access or retain clipboard content.

The legacy graphical acquisition path must not be
treated as a privacy-aware native history consumer.

## Production qualification

Actual native headless acquisition and X11 synchronization
have been exercised against a migrated historical
database containing more than 36000 observations.

Ordinary publication delivery, private exclusion,
chronology, receipt acknowledgement and historical
continuity have been verified in the tested scenarios.

Measured production idle PSS for the Python consumer
was 30361 KiB, with one thread and zero CPU ticks or
context switches during a 10.002-second observation.

Its native watcher used 776 KiB PSS over the same
measurement.

These are host-specific observations, not universal
memory or timing guarantees.

## Development

From a source checkout:

    ./run_clipboardbytes.sh --presentation-only

Run the regression suite:

    /usr/bin/python3 -m unittest discover -v

Native integration tests require actual candidate
executables and isolated fixture configuration.
Tests skipped due to missing candidates are not
considered integration passes.

Build the Debian package:

    ./packaging/build-deb.sh

The resulting package is written to dist/ by default.

## Graphical platform limitations

X11 is the established graphical presentation target.

Wayland overlay placement, always-on-top behavior
and clipboard accessibility depend on compositor
capabilities.

The native headless historical consumer does not
depend on these graphical presentation capabilities.

## Diagnostics

Legacy graphical diagnostic tracing can be enabled
with CLIPBOARDBYTES_DIAGNOSTICS=1.

Diagnostic metadata may include content digests and
process identities and should be treated as sensitive.

Avoid starting an additional historical acquisition
process merely to collect presentation diagnostics.

## Documentation

- [Native observation and delivery](docs/native-observation.md)
- [Application orchestration](docs/scripts/clipboardbytes.py.md)
- [Historical 0.2 documentation](docs/legacy-0.2-readme.md)

Earlier milestone documents retain their original
engineering context.

## Author

Tor Matz Andrén
