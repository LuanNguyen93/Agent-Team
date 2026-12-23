"""Cart arithmetic. All money is in integer cents."""


def item_count(items):
    return sum(item["quantity"] for item in items)


def total_cents(items):
    total = 0
    for item in items:
        if item["price_cents"] < 0 or item["quantity"] < 0:
            raise ValueError("price_cents and quantity must not be negative")
        total += item["price_cents"] * item["quantity"]
    return total
