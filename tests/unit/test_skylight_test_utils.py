
import os
import unittest

from unittest.mock import patch

from tests.integration.credential_utils import (
    TestConfigurationError,
)

from tests.integration.skylight_test_utils import (
    write_tests_enabled,
    get_write_frame_id,
)


class TestSkylightWriteSafeguards(unittest.TestCase):

    def setUp(self):
        env_patch = patch.dict(os.environ, {}, clear=True)
        env_patch.start()
        self.addCleanup(env_patch.stop)

    def enable_writes(self):
        os.environ["CGM_RUN_LIVE_TESTS"] = "1"
        os.environ["CGM_ALLOW_TEST_WRITES"] = "1"

    def test_writes_disabled_by_default(self):
        self.assertFalse(write_tests_enabled())

    def test_live_tests_do_not_enable_writes(self):
        os.environ["CGM_RUN_LIVE_TESTS"] = "1"
        self.assertFalse(write_tests_enabled())

    def test_write_permission_requires_live_tests(self):
        os.environ["CGM_ALLOW_TEST_WRITES"] = "1"
        self.assertFalse(write_tests_enabled())

    def test_explicit_write_permission(self):
        self.enable_writes()
        self.assertTrue(write_tests_enabled())

    def test_missing_write_frame(self):
        self.enable_writes()

        os.environ["CGM_TEST_SKYLIGHT_FRAME_ID"] = "production"

        with self.assertRaises(TestConfigurationError):
            get_write_frame_id()

    def test_missing_protected_frame(self):
        self.enable_writes()

        os.environ["CGM_TEST_SKYLIGHT_WRITE_FRAME_ID"] = "test"

        with self.assertRaises(TestConfigurationError):
            get_write_frame_id()

    def test_protected_frame_rejected(self):
        self.enable_writes()

        os.environ["CGM_TEST_SKYLIGHT_FRAME_ID"] = "production"
        os.environ["CGM_TEST_SKYLIGHT_WRITE_FRAME_ID"] = "production"

        with self.assertRaises(TestConfigurationError):
            get_write_frame_id()

    def test_dedicated_test_frame_accepted(self):
        self.enable_writes()

        os.environ["CGM_TEST_SKYLIGHT_FRAME_ID"] = "production"
        os.environ["CGM_TEST_SKYLIGHT_WRITE_FRAME_ID"] = "test"

        self.assertEqual(get_write_frame_id(), "test")

    def test_write_frame_rejected_without_permission(self):
        os.environ["CGM_RUN_LIVE_TESTS"] = "1"
        os.environ["CGM_TEST_SKYLIGHT_FRAME_ID"] = "production"
        os.environ["CGM_TEST_SKYLIGHT_WRITE_FRAME_ID"] = "test"

        with self.assertRaises(TestConfigurationError):
            get_write_frame_id()


if __name__ == "__main__":
    unittest.main(verbosity=2)
