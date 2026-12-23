def discount_cents(subtotal_cents: int) -> int:
    if subtotal_cents <= 0:
        raise ValueError("subtotal must be positive")
    if subtotal_cents >= 50000:
        percent = 10
    elif subtotal_cents >= 10000:
        percent = 6
    else:
        percent = 0
    return min(subtotal_cents * percent // 100, 7500)
