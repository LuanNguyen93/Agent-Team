# Order discount

`discount_cents(subtotal_cents: int) -> int` in `discount.py` returns the
discount amount in cents (not the discounted total).

| Subtotal (cents)      | Rate |
|-----------------------|------|
| below 10000           | 0%   |
| 10000 up to 49999     | 5%   |
| 50000 and above       | 10%  |

- A subtotal exactly on a boundary belongs to the higher tier.
- Fractions of a cent are rounded down.
- The discount never exceeds 7500 cents.
- A subtotal of zero or less raises `ValueError`.
