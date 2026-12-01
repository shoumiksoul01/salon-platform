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

## The receipt and the sandbox payment

`payment_mode` is stored on the booking (migration `20261201100000_add_booking_payment_mode.sql`), so a
pending deposit and a pending full payment can be told apart.

- `GET /api/v1/bookings/{id}` (customer): one of their own bookings in the same shape as the `POST` answer.
  Someone else's booking and an unknown id both answer 404 `booking_not_found`.
- `POST /api/v1/bookings/{id}/pay` (customer): **sandbox payment**. It stands in for the real gateway (FR-07.1,
  SSLCommerz) so a deposit or full payment can be tried end to end. It takes no money. For a booking that is
  `pending` with a running hold and `payment_mode` `deposit` or `full` it sets `paid_poisha` to the amount due
  now, `payment_status` `paid`, clears the hold, writes a `payments` row with a `SIM-` reference, and sets the
  status to `confirmed` (or leaves it `pending` when the shop approves bookings itself). Errors: 404
  `booking_not_found`, 409 `invalid_status` (pay at shop, already paid, or not pending), 409 `hold_expired`.

## Public offers and the priced review (BOOK-01, BOOK-03)

No login, approved shops only (others answer 404 `shop_not_found`).

- `GET /api/v1/shops/{id}/offers`: offers that are switched on and have not ended yet, soonest end first
  (`{ items, total, limit, offset }`, same shape as the owner's offers).
- `GET /api/v1/shops/{id}/review?service_ids=...&starts_at=...&staff_id=...`: the booking in progress, priced by
  the server (services minus the best offer), for the review page. Nothing is saved. `staff_id` is optional.
  Errors: 400 `unknown_service`, 400 `invalid_start` (no time zone), 404 `staff_not_found`. The total here is the
  same one `POST /bookings` then charges.

## Moving a booking through the visit (FR-04.4) and cancelling (shop side)

All answer with the updated booking in the `OwnerBooking` shape. What is allowed right now is the `actions`
list of the booking (`app/booking_rules.py`, `owner_actions`); anything else answers 409 `invalid_status`.

- Owner: `POST /shops/me/bookings/{id}/arrive | start | complete | no_show` (no body) and
  `POST /shops/me/bookings/{id}/cancel` with `{ "reason": "..." }` (1 to 500 characters, shown to the customer).
- Staff: `POST /staff/me/bookings/{id}/arrive | start | complete | no_show`, only for their own bookings
  (404 `booking_not_found` otherwise). Staff never get `cancel`.
- Steps: `arrive` needs `confirmed` and the booking day; `start` needs `arrived`; `complete` needs `in_service`;
  `no_show` needs `confirmed` and a start time that has passed.
- Money: **reject and cancel give back everything paid** (each paid payment becomes `refunded`, a processed
  `refunds` row is written, the booking becomes `payment_status` `refunded`; no gateway is called yet).
  **complete collects what is still unpaid at the shop** (the whole total for pay at shop, the rest after a
  deposit) as a `pay_at_shop` payment and sets `paid_poisha` to the total.

## The customer cancels or reschedules (FR-04.3)

Both POSTs answer with the updated booking in the `MyBooking` shape (the one `GET /me/bookings` returns). What is
allowed is `can_cancel` and `can_reschedule` of the booking (`customer_flags` in `app/booking_rules.py`).

- `POST /me/bookings/{id}/cancel` with an optional `{ "reason": "..." }` (up to 500 characters; a code such as
  `plans` or free text). Needs `pending` or `confirmed`.
- `POST /me/bookings/{id}/reschedule` with `{ "starts_at": "2026-12-10T04:00:00Z" }`. Needs `pending` or
  `confirmed` and no payment hold. Same services, price and staff member; the length stays the same. The time
  is checked with the same rules as `/slots`, except that the booking's own time does not block it
  (`ignore_booking_id` in `app/availability.py`). Both "I am coming" columns are cleared. A pending booking
  stays pending.
- `GET /me/bookings/{id}/reschedule-options` lists the days of the next 14 Dhaka days that have free times
  for this booking: `[{ "date": "2026-12-10", "slots": ["...Z", ...] }]`. The time the booking has now is left out.
- Errors: 404 `booking_not_found`; 409 `change_window_closed` (inside the shop's `cancellation_window_hours`);
  409 `invalid_status` (any other state, or a reschedule while waiting for payment); 409 `slot_taken`; 400
  `same_time`; 400 `invalid_start` (no time zone).
- Money: cancelling gives back everything paid, exactly like the shop's cancel (a processed `refunds` row, the
  booking becomes `payment_status` `refunded`; no gateway is called yet, that is FR-07.1). Changes are only
  allowed inside the free window, so the refund is always the full amount.
- Notifications: the shop owner gets `booking_cancelled` or `booking_rescheduled`; a customer who got money
  back gets `refund_issued`.

## The customer says "I am coming" (FR-05.2)

`POST /me/bookings/{id}/confirm` (customer, no body) answers with the `MyBooking` shape. It works when the shop has
asked (`confirmation_requested_at` is set, FR-05.1), the booking is `confirmed` and the customer has not answered yet
(`can_confirm`). It sets `customer_confirmed_at`. Errors: 404 `booking_not_found` (not the customer's booking);
409 `invalid_status` (not asked, already answered, or not `confirmed`). The owner is not sent a notification (there is
no notification type for it); the owner's booking list shows `customer_confirmed_at`. A reschedule clears the answer.
