import logging
import math
import os
import unittest

from contextlib import redirect_stdout, redirect_stderr
from datetime import datetime

from pydexcom import Dexcom

from tests.integration.credential_utils import (
    live_tests_enabled,
    get_dexcom_credentials,
    get_dexcom_region,
)


@unittest.skipUnless(
    live_tests_enabled(),
    "Live integration tests are disabled"
)
class TestDexcomIntegration(unittest.TestCase):

    def test_current_glucose_reading(self):
        """Retrieve and validate a live Dexcom reading."""

        username, password = get_dexcom_credentials()
        region = get_dexcom_region()

        # Prevent third-party diagnostic output from
        # exposing private information in CI logs.
        previous_log_level = logging.root.manager.disable

        try:
            logging.disable(logging.CRITICAL)

            with open(os.devnull, "w") as output:
                with redirect_stdout(output), redirect_stderr(output):
                    dexcom = Dexcom(
                        username=username,
                        password=password,
                        region=region
                    )

                    reading = dexcom.get_current_glucose_reading()

        except Exception as error:
            raise AssertionError(
                "Dexcom API request failed: "
                f"{type(error).__name__}"
            ) from None

        finally:
            logging.disable(previous_log_level)

        self.assertTrue(
            reading is not None,
            "No recent glucose reading available"
        )

        value = reading.value

        self.assertTrue(
            isinstance(value, (int, float))
            and not isinstance(value, bool)
            and math.isfinite(value)
            and value > 0,
            "Invalid glucose reading"
        )

        self.assertTrue(
            isinstance(reading.datetime, datetime),
            "Invalid reading timestamp"
        )

        self.assertTrue(
            reading.datetime.utcoffset() is not None,
            "Reading timestamp has no timezone"
        )

        self.assertTrue(
            isinstance(reading.trend_description, str)
            and bool(reading.trend_description),
            "Missing trend description"
        )

        self.assertTrue(
            isinstance(reading.trend_arrow, str)
            and bool(reading.trend_arrow),
            "Missing trend arrow"
        )


if __name__ == "__main__":
    unittest.main(verbosity=2)
