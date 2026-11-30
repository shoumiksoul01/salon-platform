# Creating a booking (FR-03.3)

`POST /api/v1/bookings` (customer, login needed). One call makes the booking. The response is the same
shape as `BookingReceipt` in `frontend/src/api/checkout.ts`, plus `hold_expires_at` and
`amount_due_now_poisha`.

Request (extra fields such as `customer_name`, `customer_phone` and `notes` are ignored; the booking uses
the customer's profile):

```json
{
  "shop_id": "...",
  "service_ids": ["..."],
  "staff_id": null,
  "starts_at": "2026-12-10T04:00:00Z",
  "payment_mode": "pay_at_shop",
  "payment_method": "pay_at_shop"
}
```

`staff_id: null` means anyone free; the backend picks one (the first by name) before the insert.

Rules:

- The server prices the booking itself from the ids: sum of the active services, minus the best active offer
  (same rule as `bestOffer` in `bookFlow.ts`). The client never sends a price.
- `payment_mode` must be in the shop's `allowed_payment_modes`. `deposit` and `full` need `payment_method`
  `bkash`, `nagad` or `card`; `pay_at_shop` always stores `pay_at_shop`.
- `pay_at_shop`: status `confirmed`, or `pending` when the shop `requires_booking_approval`. No hold.
- `deposit` or `full`: status `pending` with `hold_expires_at` = now + 15 minutes, `payment_status` `pending`,
  `paid_poisha` 0. The online payment (FR-07.1) turns it into `confirmed` or leaves it for the owner.
  A hold that runs out is cancelled by the next booking attempt for that staff member (schema decision 2(c)).
- The start must be a free slot as in `docs/slots.md` (hours, breaks, time off, bookings, more than 4 h ahead).
- The database exclusion constraint `bookings_no_double_booking` is the final judge: two people sending the same
  slot at once get one 201 and one 409.

Errors: 404 `shop_not_found`, 404 `staff_not_found`, 400 `unknown_service`, 400 `payment_mode_not_allowed`,
400 `invalid_payment_method`, 400 `invalid_start` (no time zone), 409 `slot_taken`.
