# Cart total

`total_cents(items)` returns the sum of `price_cents * quantity` over `items`.

- Each item is a dict with integer `price_cents` and `quantity` (types are
  validated before this layer).
- An empty list totals 0.
- A negative `price_cents` or `quantity` raises `ValueError`.
