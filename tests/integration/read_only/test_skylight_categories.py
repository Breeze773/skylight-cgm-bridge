import asyncio
import logging
import os
import unittest

from contextlib import redirect_stdout, redirect_stderr

from pyskylight import PasswordAuth, Skylight

from tests.integration.credential_utils import (
    live_tests_enabled,
    get_skylight_credentials,
    get_skylight_frame_id,
)


@unittest.skipUnless(
    live_tests_enabled(),
    "Live integration tests are disabled"
)
class TestSkylightCategoriesIntegration(
    unittest.IsolatedAsyncioTestCase
):

    async def test_get_categories(self):
        """Retrieve and validate Skylight categories."""

        email, password = get_skylight_credentials()
        frame_id = get_skylight_frame_id()

        previous_log_level = logging.root.manager.disable

        try:
            logging.disable(logging.CRITICAL)

            with open(os.devnull, "w") as output:
                with redirect_stdout(output), redirect_stderr(output):
                    async with asyncio.timeout(60):
                        async with Skylight(
                            PasswordAuth(email, password)
                        ) as skylight:

                            categories = await skylight.get_categories(
                                frame_id
                            )

        except Exception as error:
            raise AssertionError(
                "Skylight category retrieval failed: "
                f"{type(error).__name__}"
            ) from None

        finally:
            logging.disable(previous_log_level)

        self.assertTrue(
            isinstance(categories, list),
            "Expected a list of Skylight categories"
        )

        category_ids = set()

        for category in categories:

            self.assertTrue(
                bool(getattr(category, "id", None)),
                "Category has no ID"
            )

            self.assertTrue(
                isinstance(category.label, str)
                and bool(category.label.strip()),
                "Category has no valid label"
            )

            self.assertTrue(
                hasattr(category, "color"),
                "Category has no color field"
            )

            category_id = str(category.id)

            self.assertTrue(
                category_id not in category_ids,
                "Duplicate category ID detected"
            )

            category_ids.add(category_id)


if __name__ == "__main__":
    unittest.main(verbosity=2)
