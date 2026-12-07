
import unittest

from config_loader import ConfigError, validate_config


class TestColorConfig(unittest.TestCase):

    def setUp(self):
        self.config = {
            "timezone": "America/Chicago",
            "poll_interval_seconds": 60,
            "dexcom": {
                "region": "us",
                "stale_after_minutes": 10
            },
            "skylight": {
                "frame_id": "100",
                "category_ids": ["1000"],
                "event_title_prefix": "BG",
                "managed_since": "2026-01-01",
                "color_coding": {
                    "enabled": True,
                    "low_threshold": 70,
                    "high_threshold": 180,
                    "category_ids": {
                        "low": "1001",
                        "normal": "1002",
                        "high": "1003"
                    }
                }
            }
        }

        self.color = self.config[
            "skylight"
        ]["color_coding"]

    def test_valid_color_config(self):
        self.assertEqual(
            validate_config(self.config),
            self.config
        )

    def test_missing_color_config(self):
        del self.config["skylight"]["color_coding"]
        validate_config(self.config)

    def test_disabled_color_config(self):
        self.color["enabled"] = False
        validate_config(self.config)

    def test_disabled_minimal_config(self):
        self.config["skylight"]["color_coding"] = {
            "enabled": False
        }
        validate_config(self.config)

    def test_invalid_color_config_type(self):
        self.config["skylight"]["color_coding"] = []
        with self.assertRaises(ConfigError):
            validate_config(self.config)

    def test_missing_enabled(self):
        del self.color["enabled"]
        with self.assertRaises(ConfigError):
            validate_config(self.config)

    def test_invalid_enabled_type(self):
        for value in ("true", 1, None, []):
            with self.subTest(value=value):
                self.color["enabled"] = value
                with self.assertRaises(ConfigError):
                    validate_config(self.config)

    def test_missing_low_threshold(self):
        del self.color["low_threshold"]
        with self.assertRaises(ConfigError):
            validate_config(self.config)

    def test_missing_high_threshold(self):
        del self.color["high_threshold"]
        with self.assertRaises(ConfigError):
            validate_config(self.config)

    def test_equal_thresholds(self):
        self.color["low_threshold"] = 180
        with self.assertRaises(ConfigError):
            validate_config(self.config)

    def test_reversed_thresholds(self):
        self.color["low_threshold"] = 200
        with self.assertRaises(ConfigError):
            validate_config(self.config)

    def test_invalid_low_thresholds(self):
        for value in (
            0, -1, "70", True, None,
            float("inf"), float("nan")
        ):
            with self.subTest(value=value):
                self.color["low_threshold"] = value
                with self.assertRaises(ConfigError):
                    validate_config(self.config)

    def test_invalid_high_thresholds(self):
        for value in (
            0, -1, "180", True, None,
            float("inf"), float("nan")
        ):
            with self.subTest(value=value):
                self.color["high_threshold"] = value
                with self.assertRaises(ConfigError):
                    validate_config(self.config)

    def test_custom_thresholds(self):
        self.color["low_threshold"] = 80
        self.color["high_threshold"] = 200
        validate_config(self.config)

    def test_missing_category_ids(self):
        del self.color["category_ids"]
        with self.assertRaises(ConfigError):
            validate_config(self.config)

    def test_invalid_category_ids_type(self):
        self.color["category_ids"] = ["1001", "1002", "1003"]
        with self.assertRaises(ConfigError):
            validate_config(self.config)

    def test_missing_range_category(self):
        del self.color["category_ids"]["high"]
        with self.assertRaises(ConfigError):
            validate_config(self.config)

    def test_invalid_category_id(self):
        for value in (
            "", " ", None, 1001,
            "LOW_CATEGORY_ID",
            " 1001 "
        ):
            with self.subTest(value=value):
                self.color["category_ids"]["low"] = value
                with self.assertRaises(ConfigError):
                    validate_config(self.config)

    def test_duplicate_category_ids(self):
        self.color["category_ids"]["high"] = "1001"
        with self.assertRaises(ConfigError):
            validate_config(self.config)

    def test_category_matches_fallback(self):
        self.color["category_ids"]["normal"] = "1000"
        with self.assertRaises(ConfigError):
            validate_config(self.config)


    def test_valid_recovery_categories(self):
        self.config["skylight"]["recovery_category_sets"] = [
            ["2001"],
            ["2002", "2003"]
        ]
        validate_config(self.config)

    def test_empty_recovery_categories(self):
        self.config["skylight"]["recovery_category_sets"] = []
        validate_config(self.config)

    def test_invalid_recovery_categories_type(self):
        for value in ("2001", {}, None):
            with self.subTest(value=value):
                self.config["skylight"]["recovery_category_sets"] = value

                with self.assertRaises(ConfigError):
                    validate_config(self.config)

    def test_invalid_recovery_assignment(self):
        for assignment in (
            [],
            "2001",
            [None],
            [1001],
            [""],
            [" "],
            [" 2001 "],
            ["HIGH_CATEGORY_ID"],
        ):
            with self.subTest(assignment=assignment):
                self.config["skylight"]["recovery_category_sets"] = [
                    assignment
                ]

                with self.assertRaises(ConfigError):
                    validate_config(self.config)

    def test_duplicate_recovery_category_ids(self):
        self.config["skylight"]["recovery_category_sets"] = [
            ["2001", "2001"]
        ]

        with self.assertRaises(ConfigError):
            validate_config(self.config)

    def test_disabled_color_config_without_thresholds(self):
        self.color["enabled"] = False

        del self.color["low_threshold"]
        del self.color["high_threshold"]

        validate_config(self.config)

    def test_disabled_color_config_invalid_mapping(self):
        self.color["enabled"] = False
        self.color["category_ids"]["high"] = ""

        with self.assertRaises(ConfigError):
            validate_config(self.config)



if __name__ == "__main__":
    unittest.main()
