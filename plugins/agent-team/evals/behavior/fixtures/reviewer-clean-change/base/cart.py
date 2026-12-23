"""Cart arithmetic. All money is in integer cents."""


def item_count(items):
    return sum(item["quantity"] for item in items)
