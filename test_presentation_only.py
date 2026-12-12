"""Presentation must not introduce another historical writer."""

import contextlib
import io
import unittest

from unittest.mock import patch

import clipboardbytes as application


class PresentationOnlyTests(unittest.TestCase):

    def test_presentation_only_disables_both_history_paths(self):
        with (
            patch.object(
                application.sys,
                "argv",
                [
                    "clipboardbytes",
                    "--headless",
                    "--presentation-only",
                ],
            ),
            patch.object(
                application,
                "QApplication",
            ) as qt,
            patch.object(
                application,
                "QCoreApplication",
            ) as core,
            patch.object(
                application,
                "ClipboardSignal",
            ) as clipboard,
            patch.object(
                application,
                "OrderedClipboardRegisterWriter",
            ) as legacy,
            patch.object(
                application,
                "NativeConsumer",
            ) as native,
            patch.object(
                application,
                "native_configuration",
            ) as configuration,
            patch.object(
                application,
                "REGISTER",
            ) as register,
        ):
            qt.return_value.exec.return_value = 0

            register.is_file.return_value = True

            result = application.main()

            self.assertEqual(result, 0)

            qt.assert_called_once_with(
                ["clipboardbytes"]
            )

            core.assert_not_called()

            clipboard.assert_called_once()

            self.assertIs(
                clipboard.call_args.kwargs[
                    "history_enabled"
                ],
                False,
            )

            legacy.assert_not_called()
            native.assert_not_called()
            configuration.assert_not_called()

            register.is_file.assert_not_called()

    def test_conflicting_modes_fail_before_qt_initialization(self):
        with (
            patch.object(
                application.sys,
                "argv",
                [
                    "clipboardbytes",
                    "--presentation-only",
                    "--native-history",
                ],
            ),
            patch.object(
                application,
                "QApplication",
            ) as qt,
            patch.object(
                application,
                "QCoreApplication",
            ) as core,
            patch.object(
                application,
                "native_configuration",
            ) as configuration,
            contextlib.redirect_stderr(
                io.StringIO()
            ) as diagnostics,
        ):
            self.assertEqual(
                application.main(),
                2,
            )

            qt.assert_not_called()
            core.assert_not_called()
            configuration.assert_not_called()

            self.assertIn(
                "conflicting acquisition modes",
                diagnostics.getvalue(),
            )


if __name__ == "__main__":
    unittest.main()
