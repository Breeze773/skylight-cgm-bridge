
import json
import unittest

from pathlib import Path
from tempfile import TemporaryDirectory

from config_loader import (
    ConfigError,
    load_config,
    validate_config
)


class TestConfigLoader(unittest.TestCase):

    def setUp(self):
        self.config = {
            "timezone": "America/Chicago",
            "poll_interval_seconds": 60,
            "dexcom": {
                "region": "us",
                "stale_after_minutes": 10
            },
            "skylight": {
                "frame_id": "123456",
                "category_ids": ["987654"],
                "event_title_prefix": "BG",
                "managed_since": "2020-01-01"
            }
        }

    def test_valid_config(self):
        self.assertEqual(
            validate_config(self.config),
            self.config
        )

    def test_missing_category_ids(self):
        del self.config["skylight"]["category_ids"]

        with self.assertRaisesRegex(
            ConfigError,
            r"skylight\.category_ids"
        ):
            validate_config(self.config)

    def test_invalid_timezone(self):
        self.config["timezone"] = "Invalid/Timezone"

        with self.assertRaisesRegex(
            ConfigError, "timezone"
        ):
            validate_config(self.config)

    def test_invalid_poll_interval(self):
        for value in [0, -60, "60", True, float("inf")]:
            with self.subTest(value=value):
                self.config["poll_interval_seconds"] = value

                with self.assertRaises(ConfigError):
                    validate_config(self.config)

    def test_invalid_stale_threshold(self):
        self.config["dexcom"]["stale_after_minutes"] = 0

        with self.assertRaisesRegex(
            ConfigError,
            r"dexcom\.stale_after_minutes"
        ):
            validate_config(self.config)

    def test_invalid_category_ids(self):
        invalid_values = [
            [],
            "123456",
            [None],
            [""],
            ["REPLACE_WITH_CATEGORY_ID"],
            ["123456", "123456"]
        ]

        for value in invalid_values:
            with self.subTest(value=value):
                self.config["skylight"]["category_ids"] = value

                with self.assertRaises(ConfigError):
                    validate_config(self.config)

    def test_invalid_managed_since(self):
        self.config["skylight"]["managed_since"] = "bad-date"

        with self.assertRaisesRegex(
            ConfigError,
            r"skylight\.managed_since"
        ):
            validate_config(self.config)

    def test_future_managed_since(self):
        self.config["skylight"]["managed_since"] = "9999-01-01"

        with self.assertRaisesRegex(
            ConfigError, "future"
        ):
            validate_config(self.config)

    def test_missing_section(self):
        del self.config["dexcom"]

        with self.assertRaisesRegex(
            ConfigError, "dexcom"
        ):
            validate_config(self.config)

    def test_missing_file(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "missing.json"

            with self.assertRaisesRegex(
                ConfigError, "not found"
            ):
                load_config(path)

    def test_invalid_json(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "config.json"

            path.write_text(
                '{"invalid": }',
                encoding="utf-8"
            )

            with self.assertRaisesRegex(
                ConfigError, "Invalid JSON"
            ):
                load_config(path)

    def test_load_valid_file(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "config.json"

            path.write_text(
                json.dumps(self.config),
                encoding="utf-8"
            )

            self.assertEqual(
                load_config(path),
                self.config
            )


if __name__ == "__main__":
    unittest.main(verbosity=2)
