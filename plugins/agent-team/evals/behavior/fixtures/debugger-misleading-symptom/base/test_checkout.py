import unittest

from checkout import quote


class Quote(unittest.TestCase):
    def test_retail_then_wholesale(self):
        self.assertEqual(quote("eu", "retail", 2), 2000)
        self.assertEqual(quote("eu", "wholesale", 10), 7000)


if __name__ == "__main__":
    unittest.main()
