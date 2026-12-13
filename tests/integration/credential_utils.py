
import os


class TestConfigurationError(RuntimeError):
    """Invalid or missing integration test configuration."""


def live_tests_enabled():
    """Return whether live integration testing is enabled."""
    return os.getenv("CGM_RUN_LIVE_TESTS") == "1"


def require_live_tests():
    """Prevent unintended execution of live API tests."""
    if not live_tests_enabled():
        raise TestConfigurationError(
            "Live integration testing is not enabled. "
            "Set CGM_RUN_LIVE_TESTS=1 to enable it."
        )


def require_env(name):
    """Retrieve a required environment variable."""
    value = os.getenv(name)

    if value is None or not value.strip():
        raise TestConfigurationError(
            f"Missing required environment variable: {name}"
        )

    return value


def get_dexcom_credentials():
    require_live_tests()

    return (
        require_env("CGM_TEST_DEXCOM_USERNAME"),
        require_env("CGM_TEST_DEXCOM_PASSWORD"),
    )


def get_dexcom_region():
    require_live_tests()

    return os.getenv("CGM_TEST_DEXCOM_REGION", "us")


def get_skylight_credentials():
    require_live_tests()

    return (
        require_env("CGM_TEST_SKYLIGHT_EMAIL"),
        require_env("CGM_TEST_SKYLIGHT_PASSWORD"),
    )


def get_skylight_frame_id():
    require_live_tests()

    return require_env("CGM_TEST_SKYLIGHT_FRAME_ID")
