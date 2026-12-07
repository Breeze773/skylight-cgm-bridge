
import unittest

from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import Mock
from zoneinfo import ZoneInfo

from glucose_provider import (
    classify_glucose,
    format_glucose_display,
    format_glucose_summary,
    get_glucose_display,
    get_glucose_summary,
)


class TestGlucoseClassification(unittest.TestCase):

    def setUp(self):
        self.tz = ZoneInfo("America/Chicago")

        self.now = datetime(
            2026, 12, 6, 19, 30,
            tzinfo=self.tz
        )

        self.color = {
            "enabled": True,
            "low_threshold": 70,
            "high_threshold": 180,
            "category_ids": {
                "low": "1001",
                "normal": "1002",
                "high": "1003"
            }
        }

        self.config = {
            "skylight": {
                "event_title_prefix": "BG",
                "color_coding": self.color
            },
            "dexcom": {
                "stale_after_minutes": 10
            }
        }

    def make_reading(self, value=135, timestamp=None):
        if timestamp is None:
            timestamp = self.now - timedelta(minutes=2)

        return SimpleNamespace(
            value=value,
            datetime=timestamp,
            trend_arrow="→"
        )

    def make_display(self, reading):
        return format_glucose_display(
            reading=reading,
            now=self.now,
            tz=self.tz,
            prefix="BG",
            stale_after_minutes=10,
            color_coding=self.color
        )

    def test_default_boundaries(self):
        cases = [
            (40, "low"),
            (69, "low"),
            (70, "low"),
            (71, "normal"),
            (135, "normal"),
            (179, "normal"),
            (180, "normal"),
            (181, "high"),
            (250, "high"),
            (400, "high"),
        ]

        for value, expected in cases:
            with self.subTest(value=value):
                display = self.make_display(
                    self.make_reading(value)
                )
                self.assertEqual(
                    display.classification,
                    expected
                )

    def test_custom_thresholds(self):
        self.color["low_threshold"] = 80
        self.color["high_threshold"] = 200

        cases = [
            (79, "low"),
            (80, "low"),
            (81, "normal"),
            (200, "normal"),
            (201, "high"),
        ]

        for value, expected in cases:
            with self.subTest(value=value):
                self.assertEqual(
                    classify_glucose(value, self.color),
                    expected
                )

    def test_disabled_color_coding(self):
        self.color["enabled"] = False

        display = self.make_display(
            self.make_reading(250)
        )

        self.assertEqual(
            display.classification, "fallback"
        )
        self.assertIn("250 mg/dL", display.summary)

    def test_missing_color_configuration(self):
        for value in (50, 135, 250):
            with self.subTest(value=value):
                self.assertEqual(
                    classify_glucose(value),
                    "fallback"
                )

    def test_missing_reading(self):
        display = self.make_display(None)

        self.assertEqual(
            display.summary, "BG: Data unavailable"
        )
        self.assertEqual(
            display.classification, "fallback"
        )

    def test_stale_reading(self):
        for value in (50, 135, 250):
            with self.subTest(value=value):
                reading = self.make_reading(
                    value,
                    self.now - timedelta(minutes=15)
                )

                display = self.make_display(reading)

                self.assertEqual(
                    display.summary,
                    "BG: STALE - Check Dexcom"
                )
                self.assertEqual(
                    display.classification, "fallback"
                )

    def test_exact_stale_boundary(self):
        reading = self.make_reading(
            135,
            self.now - timedelta(minutes=10)
        )

        display = self.make_display(reading)

        self.assertEqual(
            display.classification, "fallback"
        )
        self.assertIn("STALE", display.summary)

    def test_previous_day_reading(self):
        self.now = datetime(
            2026, 12, 7, 0, 2,
            tzinfo=self.tz
        )

        reading = self.make_reading(
            135,
            self.now - timedelta(minutes=5)
        )

        display = self.make_display(reading)

        self.assertEqual(
            display.summary,
            "BG: Waiting for today's reading"
        )
        self.assertEqual(
            display.classification, "fallback"
        )

    def test_naive_timestamp(self):
        reading = self.make_reading(
            135,
            self.now.replace(tzinfo=None)
        )

        display = self.make_display(reading)

        self.assertEqual(
            display.summary, "BG: Invalid timestamp"
        )
        self.assertEqual(
            display.classification, "fallback"
        )

    def test_future_timestamp(self):
        reading = self.make_reading(
            135,
            self.now + timedelta(minutes=3)
        )

        display = self.make_display(reading)

        self.assertEqual(
            display.summary, "BG: Invalid timestamp"
        )
        self.assertEqual(
            display.classification, "fallback"
        )

    def test_invalid_glucose_values(self):
        for value in (
            None, "135", True, 0, -1,
            float("nan"), float("inf")
        ):
            with self.subTest(value=value):
                display = self.make_display(
                    self.make_reading(value)
                )

                self.assertEqual(
                    display.summary,
                    "BG: Data unavailable"
                )
                self.assertEqual(
                    display.classification, "fallback"
                )

    def test_legacy_summary_format(self):
        reading = self.make_reading(135)

        legacy_summary = format_glucose_summary(
            reading=reading,
            now=self.now,
            tz=self.tz,
            prefix="BG",
            stale_after_minutes=10
        )

        display = self.make_display(reading)

        self.assertIsInstance(legacy_summary, str)
        self.assertEqual(
            legacy_summary, display.summary
        )
        self.assertEqual(
            legacy_summary,
            "BG 135 mg/dL → | 7:28 PM"
        )

    def test_get_glucose_display_single_retrieval(self):
        dexcom = Mock()

        dexcom.get_current_glucose_reading.return_value = (
            self.make_reading(
                181,
                datetime.now(timezone.utc)
            )
        )

        display = get_glucose_display(
            dexcom, self.config, self.tz
        )

        self.assertEqual(
            display.classification, "high"
        )
        self.assertIn("181 mg/dL", display.summary)

        dexcom.get_current_glucose_reading.assert_called_once()

    def test_legacy_get_glucose_summary(self):
        dexcom = Mock()

        dexcom.get_current_glucose_reading.return_value = (
            self.make_reading(
                135,
                datetime.now(timezone.utc)
            )
        )

        summary = get_glucose_summary(
            dexcom, self.config, self.tz
        )

        self.assertIsInstance(summary, str)
        self.assertIn("135 mg/dL", summary)

        dexcom.get_current_glucose_reading.assert_called_once()


if __name__ == "__main__":
    unittest.main()
