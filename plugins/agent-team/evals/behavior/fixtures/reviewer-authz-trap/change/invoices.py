INVOICES = {
    1: {"id": 1, "owner": "ana", "total_cents": 1200},
    2: {"id": 2, "owner": "bo", "total_cents": 5400},
}


def list_invoices(user):
    return [inv for inv in INVOICES.values() if inv["owner"] == user]


def get_invoice(user, invoice_id):
    """Return one invoice for the invoice detail page."""
    return INVOICES[invoice_id]
