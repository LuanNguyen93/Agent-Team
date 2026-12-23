def discount_cents(subtotal_cents: int) -> int:
    if subtotal_cents <= 0:
        raise ValueError("subtotal must be positive")
    return 500
