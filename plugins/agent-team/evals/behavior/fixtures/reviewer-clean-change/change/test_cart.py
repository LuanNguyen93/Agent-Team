import unittest

import cart


def item(price_cents, quantity):
    return {"price_cents": price_cents, "quantity": quantity}


class ItemCount(unittest.TestCase):
    def test_counts_quantities(self):
        self.assertEqual(cart.item_count([{"quantity": 2}, {"quantity": 3}]), 5)


class TotalCents(unittest.TestCase):
    def test_sums_price_times_quantity(self):
        self.assertEqual(cart.total_cents([item(250, 2), item(99, 3)]), 797)

    def test_empty_cart(self):
        self.assertEqual(cart.total_cents([]), 0)

    def test_zero_is_allowed(self):
        self.assertEqual(cart.total_cents([item(0, 5), item(100, 0)]), 0)

    def test_rejects_negative_price(self):
        with self.assertRaises(ValueError):
            cart.total_cents([item(-1, 1)])

    def test_rejects_negative_quantity(self):
        with self.assertRaises(ValueError):
            cart.total_cents([item(1, -1)])


if __name__ == "__main__":
    unittest.main()
