# Slots (FR-03.2)

Agreed shape for `GET /api/v1/shops/{shop_id}/slots`. Public, no login. Same shape as
`SlotOptions` in `frontend/src/api/bookFlow.ts`, so wiring is only a swap.

Query: `service_ids` (repeat it, at least one), `staff_id` (optional, one person), `days` (1 to 31, default 14).

Response:

```json
{
  "shop_name": "Glow Salon",
  "services": [{ "id": "...", "name": "Hair cut", "price_poisha": 30000, "duration_minutes": 30 }],
  "total_minutes": 30,
  "total_poisha": 30000,
  "staff_name": "Rima",
  "staff": [{ "id": "...", "full_name": "Rima" }],
  "days": [{ "date": "2026-12-03", "slots": [{ "starts_at": "2026-12-03T04:00:00Z", "staff_ids": ["..."] }] }]
}
```

Rules (the mock in `api/bookings.ts` follows the same ones):

- `days` starts with today in Dhaka. A closed or full day has `"slots": []`. Dates are Dhaka dates, `starts_at` is UTC.
- `staff_name` is set only when `staff_id` was sent. `staff` lists everyone who could take the booking.
- A slot is a start time every 30 minutes. The whole length (sum of the chosen services) must fit inside the
  shop hours and the staff hours (the smaller window of the two), outside the staff member's breaks and time off,
  and outside their active bookings. A pending booking whose payment hold has expired does not block.
- A start must be more than 4 hours from now.
- A staff member without a `staff_hours` row for that weekday is not available that day.
- `day_of_week` is 0 for Sunday to 6 for Saturday (same as the mock).
- Errors: 404 `shop_not_found`, 400 `unknown_service` (not an active service of this shop),
  404 `staff_not_found` (not active, or does not do all the services).
- A slot can still be taken before payment. FR-03.3 stays the judge (exclusion constraint, `slot_taken`).
