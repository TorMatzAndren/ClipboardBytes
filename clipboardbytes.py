#!/usr/bin/env python3

import sys
import os
import shutil
from pathlib import Path
from os import access, X_OK

from PyQt6.QtCore import QCoreApplication
from PyQt6.QtWidgets import QApplication

from native_consumer import NativeConsumer
from native_delivery import NativeDelivery
from native_observation import NativeObservationReader

from clipboard_signal import ClipboardSignal
from clipboard_diagnostics import ClipboardDiagnostics
from jarri_clipboard_register import (
    REGISTER,
    JarriClipboardRegister,
    OrderedClipboardRegisterWriter,
)


def native_configuration():
    executable = os.environ.get(
        "CLIPBOARDBYTES_NATIVE_EXECUTABLE"
    )

    if executable is None:
        executable = shutil.which("catcopy-native")

    if not executable:
        raise RuntimeError(
            "Native CatCopy executable unavailable"
        )

    executable = Path(executable)

    if (
        not executable.is_absolute()
        or not executable.is_file()
        or not access(executable, X_OK)
    ):
        raise RuntimeError(
            "Invalid native CatCopy executable"
        )

    register_path = Path(
        os.environ.get(
            "CLIPBOARDBYTES_NATIVE_REGISTER",
            str(REGISTER),
        )
    )

    if (
        not register_path.is_absolute()
        or not register_path.is_file()
        or not access(register_path, X_OK)
    ):
        raise RuntimeError(
            "Native Register executable unavailable"
        )

    store = os.environ.get("CATCOPY_STORE")

    if store and not Path(store).is_absolute():
        raise RuntimeError(
            "Native store path must be absolute"
        )

    return executable, register_path, store


def main():
    headless = "--headless" in sys.argv[1:]
    native_history = "--native-history" in sys.argv[1:]
    presentation_only = "--presentation-only" in sys.argv[1:]

    if native_history and presentation_only:
        print(
            "ClipboardBytes: conflicting acquisition modes",
            file=sys.stderr,
            flush=True,
        )
        return 2

    qt_argv = [
        argument
        for argument in sys.argv
        if argument not in (
            "--headless",
            "--native-history",
            "--presentation-only",
        )
    ]

    configuration = None

    if native_history:
        try:
            configuration = native_configuration()

        except RuntimeError as error:
            print(
                f"ClipboardBytes: {error}",
                file=sys.stderr,
                flush=True,
            )

            # Never silently fall back to another
            # historical acquisition mechanism.
            return 2

    if native_history and headless:
        app = QCoreApplication(qt_argv)
    else:
        app = QApplication(qt_argv)
        app.setQuitOnLastWindowClosed(False)

    app.setApplicationName("ClipboardBytes")

    diagnostics = ClipboardDiagnostics.from_environment()

    clipboard = None
    register_writer = None
    native_consumer = None

    if not (native_history and headless):
        clipboard = ClipboardSignal(
            app,
            diagnostics=diagnostics,
            history_enabled=not (native_history or presentation_only),
        )

    if native_history:
        executable, register_path, store = configuration

        reader = NativeObservationReader(
            executable,
            store,
        )

        delivery = NativeDelivery(
            reader,
            JarriClipboardRegister(register_path),
        )

        native_consumer = NativeConsumer(
            delivery,
            parent=app,
        )

        native_consumer.fault.connect(
            lambda message: print(
                f"ClipboardBytes: {message}",
                file=sys.stderr,
                flush=True,
            )
        )

        app.aboutToQuit.connect(
            native_consumer.close
        )

        native_consumer.start()

    elif (
        not presentation_only
        and REGISTER.is_file()
        and access(REGISTER, X_OK)
    ):
        register_writer = OrderedClipboardRegisterWriter(
            JarriClipboardRegister(),
            diagnostics=diagnostics,
        )

        clipboard.observation_ready.connect(
            register_writer.enqueue
        )

        app.aboutToQuit.connect(
            register_writer.close
        )

    if not headless:
        from config_store import ConfigStore
        from window_manager import WindowManager

        config = ConfigStore()
        manager = WindowManager(app, config)

        clipboard.payload_changed.connect(
            manager.update_payload
        )

        manager.start()
        clipboard.refresh()

    try:
        return app.exec()

    finally:
        if native_consumer is not None:
            native_consumer.close()


if __name__ == "__main__":
    raise SystemExit(main())
