
import os
import unittest

from unittest.mock import patch

from tests.integration.credential_utils import (
    TestConfigurationError,
    live_tests_enabled,
    require_live_tests,
    require_env,
    get_dexcom_credentials,
    get_dexcom_region,
    get_skylight_credentials,
    get_skylight_frame_id,
)


class TestIntegrationCredentials(unittest.TestCase):

    def setUp(self):
        self.env_patch = patch.dict(
            os.environ,
            {},
            clear=True
        )

        self.env_patch.start()
        self.addCleanup(self.env_patch.stop)

    def enable_live_tests(self):
        os.environ["CGM_RUN_LIVE_TESTS"] = "1"

    def test_live_tests_disabled_by_default(self):
        self.assertFalse(live_tests_enabled())

    def test_live_tests_explicitly_enabled(self):
        self.enable_live_tests()

        self.assertTrue(live_tests_enabled())

    def test_live_tests_require_opt_in(self):
        with self.assertRaises(TestConfigurationError):
            require_live_tests()

    def test_missing_environment_variable(self):
        with self.assertRaises(TestConfigurationError):
            require_env("MISSING_TEST_VARIABLE")

    def test_empty_environment_variable(self):
        for value in ("", " ", "   "):
            with self.subTest(value=value):
                os.environ["TEST_VARIABLE"] = value

                with self.assertRaises(
                    TestConfigurationError
                ):
                    require_env("TEST_VARIABLE")

    def test_valid_environment_variable(self):
        os.environ["TEST_VARIABLE"] = "test-value"

        self.assertEqual(
            require_env("TEST_VARIABLE"),
            "test-value"
        )

    def test_dexcom_credentials(self):
        self.enable_live_tests()

        os.environ["CGM_TEST_DEXCOM_USERNAME"] = (
            "fake-dexcom-user"
        )

        os.environ["CGM_TEST_DEXCOM_PASSWORD"] = (
            "fake-dexcom-password"
        )

        self.assertEqual(
            get_dexcom_credentials(),
            (
                "fake-dexcom-user",
                "fake-dexcom-password"
            )
        )

    def test_dexcom_missing_password(self):
        self.enable_live_tests()

        os.environ["CGM_TEST_DEXCOM_USERNAME"] = (
            "fake-dexcom-user"
        )

        with self.assertRaises(TestConfigurationError):
            get_dexcom_credentials()

    def test_default_dexcom_region(self):
        self.enable_live_tests()

        self.assertEqual(get_dexcom_region(), "us")

    def test_configured_dexcom_region(self):
        self.enable_live_tests()

        os.environ["CGM_TEST_DEXCOM_REGION"] = "ous"

        self.assertEqual(get_dexcom_region(), "ous")

    def test_skylight_credentials(self):
        self.enable_live_tests()

        os.environ["CGM_TEST_SKYLIGHT_EMAIL"] = (
            "test@example.com"
        )

        os.environ["CGM_TEST_SKYLIGHT_PASSWORD"] = (
            "fake-skylight-password"
        )

        self.assertEqual(
            get_skylight_credentials(),
            (
                "test@example.com",
                "fake-skylight-password"
            )
        )

    def test_skylight_missing_password(self):
        self.enable_live_tests()

        os.environ["CGM_TEST_SKYLIGHT_EMAIL"] = (
            "test@example.com"
        )

        with self.assertRaises(TestConfigurationError):
            get_skylight_credentials()

    def test_skylight_frame_id(self):
        self.enable_live_tests()

        os.environ["CGM_TEST_SKYLIGHT_FRAME_ID"] = (
            "test-frame-id"
        )

        self.assertEqual(
            get_skylight_frame_id(),
            "test-frame-id"
        )

    def test_missing_skylight_frame_id(self):
        self.enable_live_tests()

        with self.assertRaises(TestConfigurationError):
            get_skylight_frame_id()

    def test_credentials_rejected_without_opt_in(self):
        os.environ["CGM_TEST_DEXCOM_USERNAME"] = (
            "fake-user"
        )

        os.environ["CGM_TEST_DEXCOM_PASSWORD"] = (
            "fake-password"
        )

        with self.assertRaises(TestConfigurationError):
            get_dexcom_credentials()


if __name__ == "__main__":
    unittest.main(verbosity=2)
