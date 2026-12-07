# Smart booking assistant (rule-based)

A chat window that helps a customer find a salon and book a time, and answers common questions.
**There is no AI model, no external API and no new secret.** It is ordinary code: filters, the
booking system's own free-time rules and a fixed score. Reasons: the free server can take about
50 seconds to wake up (a model call would add more delay), and a model can invent prices or hours.

Code: `backend/app/routers/assistant.py` (the endpoint), `backend/app/assistant_rules.py` (pure
rules: synonyms, gender, part of the day, score). Tests: `backend/tests/test_assistant.py`.

Booking from the chat uses the existing `POST /bookings` with the customer's own login and
**pay at shop only**. There is no booking endpoint of its own.

## GET /api/v1/assistant/suggestions

Public, read only, nothing private in the answer (no owner, customer or booking ids).

| Query parameter | Meaning |
|---|---|
| `service` (repeat 1 to 3 times, each 1 to 60 characters) | What the customer wants, English or Bengali. A shop must offer **every** wanted service. |
| `gender` (`men`, `women`, `unisex`; optional) | `men` or `women` keeps shops of that category and unisex shops, and a service is only matched when its own `gender_category` fits (a woman does not get "Men's Haircut"). `unisex` or empty: anything. |
| `area` (optional, up to 40) | Matches `shops.area`, ignoring case and spaces at the ends. |
| `lat`, `lng` (optional, together) | The customer's position. Only one of them gives 422 `invalid_location`. |
| `max_total_poisha` (0 or more, 0 = no limit) | Budget for the **total of all wanted services** at one shop, after the best running offer (same rule as `/review`). |
| `date` (`YYYY-MM-DD`, optional) | A Dhaka day from today to 7 days ahead. Default today. Outside that: 400 `invalid_date`. A wrong format is 422. |
| `part_of_day` (`any`, `morning`, `afternoon`, `evening`) | Start times in Dhaka time: morning 09:00 to 11:59, afternoon 12:00 to 16:59, evening 17:00 to 21:00. Default `any`. |
| `limit` (1 to 5, default 3) | How many shops. |

Wrong numbers, too many services or an unknown `gender` or `part_of_day` give the normal 422.

### How shops are found and ranked

1. Only approved shops with a map pin. Shop gender is filtered first.
2. For every wanted thing, the shop's **cheapest active service that fits** the words and the
   gender is chosen. If one wanted thing has no service, the shop is out. Two words that mean the
   same service (for example "haircut" and "cut") pick it once.
3. Area filter, then the budget filter. The total is the sum of the chosen services minus the best
   active offer, worked out with the same `best_offer` function as `/review`.
4. The best **15** shops by a cheap score go on to the free-time step, so the endpoint stays fast.
5. For each of them, the free start times on the chosen day come from `capable_staff` and
   `free_starts_by_day` in `availability.py` (30-minute steps, more than 4 hours from now, inside
   shop and staff hours, outside breaks, time off and active bookings) and are kept when they fall in
   the part of the day. A shop with no free start left is dropped.
6. Final score, best first (`score_shop` in `assistant_rules.py`):

   | Part | Weight | How it is measured |
   |---|---|---|
   | Distance | 40% | `1 / (1 + km / 5)` |
   | Total price | 30% | cheapest total among the candidates divided by this shop's total |
   | Free-time fit | 20% | free starts in the window, at most 4, divided by 4 |
   | Gender fit | 10% | 1 for an exact category (or when it does not matter), 0.5 for a unisex shop |

   Distance counts only when `lat`/`lng` or `area` was sent. Otherwise its weight is 0 and the
   others are scaled up to sum to 1. With an area but no position, distance is measured from
   central Dhaka (the same default point as `/shops`). **Ratings are not used.** Equal scores break by
   shop name, then id, so the order never changes between calls.
7. Up to `limit` shops are returned.

### Answer

```json
{
  "items": [
    {
      "shop": { "id": "...", "name": "...", "area": "Mirpur", "address": "...", "distance_km": 1.2,
                "cover_image_url": null, "is_open_now": true, "closes_at": "21:00",
                "gender_category": "unisex", "requires_booking_approval": false,
                "allowed_payment_modes": ["pay_at_shop"], "rating_average": 0, "review_count": 0 },
      "services": [ { "id": "...", "name": "Haircut", "price_poisha": 30000, "duration_minutes": 30 } ],
      "total_poisha": 30000,
      "total_minutes": 30,
      "has_offer": false,
      "slots": [ { "starts_at": "2026-12-10T04:00:00Z", "staff_ids": ["..."] } ]
    }
  ],
  "reason": null
}
```

- `services[].price_poisha` is the list price. `total_poisha` is after the best running offer
  (`has_offer` says whether one was used). The booking page prices it again on the server.
- `slots` are the **earliest 4** free starts in the window, in UTC (`Z`). `staff_ids` are the staff
  who are free then. Send the time to `/review` and `POST /bookings` as it is.
- `distance_km` is always a number. When no `lat`/`lng` was sent it is measured from central Dhaka,
  so the chat shows it only when the customer shared a location.
- `rating_average` and `review_count` are there for display. The demo shops have no reviews, so the
  chat shows a rating only when `review_count` is above 0.

### When `items` is empty: `reason`

The first reason that applies, in this order:

| `reason` | Meaning |
|---|---|
| `no_service_match` | No shop offers the wanted services (for this gender). |
| `no_shop_in_area` | Shops offer them, but none in that area. |
| `over_budget` | Shops in the area offer them, but all cost more than the budget. |
| `no_free_slot` | Shops match, but nothing is free on that day in that part of the day. |

`reason` is `null` when `items` is not empty.

### Synonyms

A short table in `assistant_rules.py` (`SYNONYM_GROUPS`): haircut, beard, shave, facial, hair
colour, hair spa, hair wash, manicure, pedicure, each with English and Bengali words. A word that
is not in the table is searched as typed inside the service names. A word of 3 letters or fewer
("cut", "spa") must be a whole word of the service name, so "cut" does not match "Cuticle Care".

## Limits

- Rule-based only. Words are matched by a short table, not understood.
- Pay at shop only. The chat does not offer deposit or full payment.
- Ratings are not used, because the demo shops have none.
- At most 15 shops are checked for free times, and 7 days ahead.
