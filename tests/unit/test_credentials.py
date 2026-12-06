
import unittest

from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from credentials import (
    CredentialError,
    load_credentials
)


class TestCredentials(unittest.TestCase):

    def setUp(self):
        self.directory = TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)

        self.secrets_dir = Path(
            self.directory.name
        )

        self.values = {
            "dexcom_username": "test-dexcom-user",
            "dexcom_password": "test-dexcom-password",
            "skylight_email": "test@example.com",
            "skylight_password": "test-skylight-password"
        }

        for name, value in self.values.items():
            self.write_secret(name, value)

    def write_secret(self, name, value):
        path = self.secrets_dir / name
        path.write_text(value, encoding="utf-8")

    def load_secrets(self):
        return load_credentials(
            mode="secrets",
            secrets_dir=self.secrets_dir
        )

    def test_valid_secrets(self):
        credentials = self.load_secrets()

        for name, value in self.values.items():
            self.assertEqual(
                getattr(credentials, name),
                value
            )

    def test_missing_secret(self):
        path = self.secrets_dir / "dexcom_password"
        path.unlink()

        with self.assertRaisesRegex(
            CredentialError,
            "dexcom_password"
        ):
            self.load_secrets()

    def test_empty_secret(self):
        self.write_secret(
            "skylight_password", ""
        )

        with self.assertRaisesRegex(
            CredentialError,
            "skylight_password"
        ):
            self.load_secrets()

    def test_trailing_newline_removed(self):
        self.write_secret(
            "dexcom_password",
            "test-password\n"
        )

        credentials = self.load_secrets()

        self.assertEqual(
            credentials.dexcom_password,
            "test-password"
        )

    def test_password_spaces_preserved(self):
        self.write_secret(
            "dexcom_password",
            " password with spaces "
        )

        credentials = self.load_secrets()

        self.assertEqual(
            credentials.dexcom_password,
            " password with spaces "
        )

    def test_invalid_mode(self):
        with self.assertRaises(CredentialError):
            load_credentials(mode="invalid")

    def test_credentials_repr_is_safe(self):
        credentials = self.load_secrets()

        representation = repr(credentials)

        for value in self.values.values():
            self.assertNotIn(
                value,
                representation
            )

    @patch("credentials.getpass")
    @patch("builtins.input")
    def test_interactive_mode(
        self,
        mock_input,
        mock_getpass
    ):
        mock_input.side_effect = [
            self.values["dexcom_username"],
            self.values["skylight_email"]
        ]

        mock_getpass.side_effect = [
            self.values["dexcom_password"],
            self.values["skylight_password"]
        ]

        credentials = load_credentials(
            mode="interactive"
        )

        for name, value in self.values.items():
            self.assertEqual(
                getattr(credentials, name),
                value
            )

    @patch("builtins.input")
    @patch("credentials.getpass")
    def test_secrets_mode_never_prompts(
        self,
        mock_getpass,
        mock_input
    ):
        self.load_secrets()

        mock_input.assert_not_called()
        mock_getpass.assert_not_called()


if __name__ == "__main__":
    unittest.main(verbosity=2)
