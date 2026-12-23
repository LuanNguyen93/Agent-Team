import catalog
from cache import memoize


@memoize
def unit_price_cents(region, tier):
    return catalog.LIST_PRICE_CENTS[region] * catalog.TIER_PERCENT[tier] // 100
