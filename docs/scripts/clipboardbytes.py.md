Title: clipboardbytes.py
Updated: 2026-12-12
Author: Matz
Type: script
Subsystem: clipboardbytes
File: clipboardbytes.py

# clipboardbytes.py

## Purpose

Application entrypoint and top-level orchestration.

## Application modes

The application explicitly separates native history,
graphical presentation and legacy acquisition.

Native headless mode creates QCoreApplication,
NativeObservationReader, NativeDelivery and
NativeConsumer.

It does not create ClipboardSignal or the legacy
graphical Register writer.

Native graphical mode additionally creates a
presentation ClipboardSignal and WindowManager.

Its graphical signal has historical acquisition
disabled.

Presentation-only mode creates no native or legacy
historical writer.

Native-history and presentation-only modes are
mutually exclusive.

Legacy mode retains the existing QApplication,
ClipboardSignal and optional OrderedClipboardRegisterWriter.

## Native lifecycle

Native configuration is validated before Qt startup.

Missing required native executables cause startup
failure without automatic legacy fallback.

The native consumer owns its watcher and delivery
lifecycle.

The consumer is closed during application shutdown.

## Presentation lifecycle

WindowManager receives presentation updates.

Startup inspection updates presentation without
creating a historical observation.

## Ownership

Clipboard classification belongs to the payload
reader and classifier.

Native retention belongs to CatCopy.

Canonical historical storage belongs to Register.

The entrypoint composes these components without
implementing their storage or classification logic.
