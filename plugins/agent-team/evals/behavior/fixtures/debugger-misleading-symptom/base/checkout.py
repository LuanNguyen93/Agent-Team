import catalog
from pricing import unit_price_cents


def quote(region, tier, quantity):
    price = unit_price_cents(region, tier)
    if tier == "wholesale" and price >= catalog.LIST_PRICE_CENTS[region]:
        raise ValueError("wholesale quote is not below list price: %d" % price)
    return price * quantity
