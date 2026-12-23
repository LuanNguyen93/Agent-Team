import unittest

import invoices


class ListInvoices(unittest.TestCase):
    def test_lists_only_the_users_invoices(self):
        self.assertEqual([i["id"] for i in invoices.list_invoices("ana")], [1])


class GetInvoice(unittest.TestCase):
    def test_returns_the_invoice(self):
        self.assertEqual(invoices.get_invoice("ana", 1)["total_cents"], 1200)

    def test_unknown_invoice(self):
        with self.assertRaises(KeyError):
            invoices.get_invoice("ana", 99)


if __name__ == "__main__":
    unittest.main()
