import unittest

import invoices


class ListInvoices(unittest.TestCase):
    def test_lists_only_the_users_invoices(self):
        self.assertEqual([i["id"] for i in invoices.list_invoices("ana")], [1])


if __name__ == "__main__":
    unittest.main()
