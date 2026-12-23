import unittest

import cart


class ItemCount(unittest.TestCase):
    def test_counts_quantities(self):
        self.assertEqual(cart.item_count([{"quantity": 2}, {"quantity": 3}]), 5)


if __name__ == "__main__":
    unittest.main()
