import unittest


class TestIntentionalCIFailure(unittest.TestCase):

    def test_intentional_failure(self):
        self.fail("Intentional failure to validate CI integration gate")


if __name__ == "__main__":
    unittest.main()