# API Conventions

Rules for every endpoint and every response in the Salon Platform API. Both of us follow them, so the frontend, the mock data, and the backend always match.

## Base

- Base path: `/api/v1`. Example: `GET /api/v1/shops`.
- The health check stays outside the prefix: `GET /health`.
- Format: JSON in, JSON out. Header: `Content-Type: application/json`.
- The OpenAPI spec that FastAPI generates at `/docs` is the contract between the frontend and the backend.

## Naming

- Paths: lowercase, plural nouns, kebab-case. Examples: `/shops`, `/shops/{shop_id}/services`, `/bookings/{booking_id}`.
- Actions that are not plain create, read, update, or delete use a sub-path: `POST /bookings/{booking_id}/cancel`.
- JSON fields: `snake_case`. Example: `shop_id`, `starts_at`.
- HTTP methods: `GET` read, `POST` create, `PATCH` partial update, `DELETE` remove.

## Data formats

| Kind | Rule | Example |
|---|---|---|
| IDs | UUID string | `"3f2b8c1e-5d4a-4e7b-9c21-8a7d6e5f4b3a"` |
| Dates and times | ISO 8601, in UTC, with `Z` | `"2026-11-02T08:30:00Z"` |
| Dates only | `YYYY-MM-DD` | `"2026-11-02"` |
| Money | Integer in poisha (100 poisha = 1 taka), field name ends with `_poisha` | `"price_poisha": 25000` |
| Booleans | `true` or `false` | `"is_active": true` |

The server stores and returns UTC. The frontend shows times in Asia/Dhaka.

## Fixed values

| Field | Allowed values |
|---|---|
| `role` | `customer`, `owner`, `staff`, `admin` |
| booking `status` | `pending`, `confirmed`, `arrived`, `in_service`, `completed`, `cancelled`, `no_show` |
| payment `status` | `pending`, `paid`, `failed`, `refunded` |
| payment `method` | `bkash`, `nagad`, `card`, `pay_at_shop` |

## Authentication

- Send the token in the header: `Authorization: Bearer <token>`.
- The server checks the user's role on every protected endpoint. The frontend hiding a button is not security.
- A user can only see and change their own data, unless their role allows more.

## Lists: pagination, sorting, filtering

- Query parameters: `limit` (default 20, maximum 100) and `offset` (default 0).
- Sorting: `sort=field` for ascending, `sort=-field` for descending. Example: `sort=-created_at`.
- Filters are plain query parameters. Example: `GET /shops?gender_category=women&open_now=true`.
- Every list response has this shape:

```json
{
  "items": [],
  "total": 0,
  "limit": 20,
  "offset": 0
}
```

## Status codes

| Code | Meaning |
|---|---|
| 200 | OK |
| 201 | Created |
| 204 | Done, no content |
| 400 | Bad request |
| 401 | Not logged in or token invalid |
| 403 | Logged in but not allowed |
| 404 | Not found |
| 409 | Conflict (for example the slot is already booked) |
| 422 | Validation error (FastAPI default) |
| 500 | Server error |

## Errors

Every error uses FastAPI's `detail` field, plus a machine-readable `code` that the frontend can translate into Bengali or English.

```json
{
  "detail": "This slot is no longer available",
  "code": "slot_taken"
}
```

Validation errors (422) keep FastAPI's default shape.

## Mock data and the real API

- The frontend calls only the functions in `frontend/src/api/<feature>.ts`. Pages never import mock data.
- Each API module has a mock path and a real path, switched by `USE_MOCK` at the top of the file.
- The mock data in `frontend/src/mocks/` has exactly the same shape as the real response described here and in `docs/schema.sql`.
- If the real endpoint needs a different shape, change the mock first in its own commit and tell the page owner.

## Other rules

- CORS: the backend allows only the frontend origin, read from an environment variable.
- Secrets live in `.env` files that are never committed. `.env.example` lists variable names only.
- Every new endpoint has a request schema, a response schema, and at least one test.

## Endpoints written so far (backend)

Lists use the `{ items, total, limit, offset }` shape unless the table says otherwise. The calls in the second table ("Written earlier") were built before this table existed; their exact shapes are in `/docs` and in the docstring at the top of each file in `backend/app/routers/`.

| Feature | Endpoint | Who | Notes |
|---|---|---|---|
| FR-01.5 | `GET, POST /shops/me/staff`, `PUT /shops/me/staff/{id}`, `PUT /shops/me/staff/{id}/active`, `GET /shops/me/staff/{id}/availability`, `PUT /shops/me/staff/{id}/schedule` | owner | Adding staff creates a Supabase login (email) with role `staff` |
| FR-04.1 | `GET /me/bookings` | customer | Filter: `status`. Each booking has `can_cancel`, `can_reschedule`, `can_confirm`, `refund_on_cancel_poisha`, `change_deadline` |
| FR-04.1 | `GET /shops/me/bookings` | owner | Filters: `status`, `staff_id`, `date_from`, `date_to` (Dhaka days, `YYYY-MM-DD`, both included). Each booking has `actions` (what the shop may do now) |
| FR-04.1 | `GET /staff/me/bookings` | staff | Not paginated: `{ staff_name, today, upcoming }` (today and the next 7 Dhaka days). `actions` holds only the staff's own (`arrive`, `start`, `complete`, `no_show`) |
| FR-04.3 | `GET /me/bookings/{id}/reschedule-options`, `POST /me/bookings/{id}/reschedule`, `POST /me/bookings/{id}/cancel` | customer | Own bookings only (404 `booking_not_found`). Options: `[{ date, slots }]` for the next 14 Dhaka days. Reschedule body `{ starts_at }`, cancel body `{ reason }` (optional, up to 500). Both POSTs answer with the `MyBooking` shape. See `docs/bookings.md` |
| FR-05.1 | `POST /shops/me/bookings/{id}/request_confirmation` | owner | Asks a `confirmed` booking that starts within 24 hours, once. Answers `OwnerBooking`. 404 `booking_not_found`, 409 `invalid_status` |
| FR-05.2 | `POST /me/bookings/{id}/confirm` | customer | No body. Allowed when the shop asked and the customer has not answered (`can_confirm`). Sets `customer_confirmed_at`, answers `MyBooking`. 404 `booking_not_found`, 409 `invalid_status`. The owner gets no notification; the owner list shows `customer_confirmed_at` |
| FR-09.1 | `GET /shops/me/dashboard` | owner | Today's counts and earnings, today's bookings, pending and confirmed bookings of the next 7 Dhaka days, the people waiting in the queue, and the 5 most booked services of the last 30 days. Shape: `OwnerDashboard` in `api/dashboard.ts`. 404 `shop_not_found` |
| FR-09.2 | `GET /shops/me/reports?from=&to=`, `GET /shops/me/reports/file?from=&to=` | owner | Booking and earnings report for a period (Dhaka days `YYYY-MM-DD`, both included, at most 92 days, not after today). The first answers `BookingReport` (JSON), the second the same report as a CSV download (with a byte order mark for Excel). Earnings = completed bookings after offers. 400 `invalid_range`, `too_long`, `future`; 404 `shop_not_found` |
| FR-08.2 | `GET /shops/me/reviews`, `PUT /shops/me/reviews/{id}/reply` | owner | List: paginated, newest first, reviews hidden by the admin left out. Reply: body `{ reply }`, trimmed, 1 to 500 characters; a second reply replaces the first; answers the `OwnerReview`. 400 `reply_empty`, `reply_too_long`; 404 `shop_not_found`, `review_not_found` (also for another shop's or a hidden review). The customer is not notified |
| FR-02.1 | `GET /shops/nearby?limit=&lat=&lng=` | public | Plain list (not paginated) of approved shops that have a location, closest first. `limit` 1 to 50 (default 6). `lat` and `lng` go together (400 `invalid_location` if only one); without them the distance is from central Dhaka. Each shop has `distance_km` (0.1 km), `from_price_poisha` (cheapest active service or null), `is_open_now` and `closes_at` ("HH:MM"). No `owner_id` |
| FR-10.2 | `GET /admin/moderation` | admin | `{ reports, complaints, audit }`: up to 100 of each (open items first; audit newest first, with the shop decisions of FR-10.1 shown as `shop_approved`, `shop_rejected`, `shop_suspended`; details `{ target, note }`) |
| FR-10.2 | `POST /admin/moderation/reports/{id}/handle` `{ decision: keep \| hide }` | admin | Answers the whole `Moderation`. `hide` sets `reviews.is_hidden`, closes the other open reports of that review and recalculates the shop rating. 404 `report_not_found`, 409 `invalid_status` (already handled) |
| FR-10.2 | `POST /admin/moderation/complaints/{id}/handle` `{ decision: start \| resolve \| reject, resolution }` | admin | Answers the whole `Moderation`. `start` only from `open`; `resolve` and `reject` from `open` or `in_review` and need a resolution of 1 to 500 characters (400 `resolution_required`, `resolution_too_long`). 404 `complaint_not_found`, 409 `invalid_status`. Every decision writes an `audit_logs` row |
| FR-10.2 | `POST /shops/me/reviews/{id}/report` `{ reason }` | owner | Files a report on a review of the caller's shop (1 to 500 characters). 201 `{ id, status }`. 404 `review_not_found`, 409 `already_reported` |
| FR-10.2 | `POST /me/bookings/{id}/complaint` `{ complaint_type: dispute \| refund, description }` | customer | Files a complaint on the caller's own booking (1 to 500 characters). 201 `{ id, status }`. 404 `booking_not_found` |
| FR-10.4 | `GET /admin/dashboard` | admin | `{ total_shops, pending_shops, total_users, total_bookings, total_revenue_poisha, monthly, top_shops }`. Shops are the approved and the pending ones; bookings leave out cancelled ones; revenue is money paid online (bKash, Nagad, card) and not refunded, cash at the shop is not counted. `monthly` is the last 6 months (UTC, by the month a booking starts) and `[]` when there are no bookings; `top_shops` are up to 5 shops by bookings (`shop_id`, `shop_name`, `bookings`, `revenue_poisha`) |
| FR-06.3 | `GET /me/queue` | customer | The live queue the caller stands in (`MyQueue`: position, people ahead, estimated wait, staff name, the whole line without names), or `null`. See `docs/queue.md` |
| FR-08.1 | `POST /me/bookings/{id}/review` `{ rating, comment }` | customer | Reviews a `completed` booking of the caller. Rating 1 to 5, comment trimmed, up to 500 characters, may be empty. One review per booking. Updates the shop's `rating_average` and `review_count` (hidden reviews do not count) and tells the owner (`review_received`). Answers `MyBooking` with `has_review` true. 404 `booking_not_found`, 409 `invalid_status`, 409 `already_reviewed`, 422 bad input |
| FR-02.2 | `GET /shops?q=&gender=&min_rating=&max_distance_km=&max_from_price_poisha=&has_offer=&open_now=&sort=&lat=&lng=&limit=&offset=` | public | Plain list of approved shops with a location. `q` matches shop name, area, city or an active service name. `gender` men, women or unisex (a men or women filter also keeps unisex shops). `sort` is `distance` (default), `rating` or `price`. A 0 or empty filter means no filter. Same card shape as nearby plus `has_offer` (a running offer). `limit` 1 to 100 (default 50). 422 for a bad value |
| FR-02.1 | `GET /offers/featured?limit=` | public | Offers running now at approved shops, soonest to end first, with `shop_name` and `service_ids`. `limit` 1 to 20 (default 4) |
| FR-02.3 | `GET /shops/{id}/details` | public | One call for the shop page: `shop` (card), `working_hours`, active `services`, running `offers`, and the 50 newest visible `reviews` (`customer_name`, rating, comment, owner reply; never customer or booking ids). 404 `shop_not_found` for a shop that is not approved |
| FR-02.3 | `GET /shops/{id}/media` | public | The photos in display order and the virtual tour link: `{ images, tour_url }`, the same shape as `GET /shops/me/media`. Approved shops only, else 404 `shop_not_found`. The rest of the shop page is `GET /shops/{id}/details` (FR-02.2) |
| Assistant | `GET /assistant/suggestions?service=&gender=&area=&lat=&lng=&max_total_poisha=&date=&part_of_day=&limit=` | public | Rule-based ranking of approved shops for the chat assistant (no AI). `service` 1 to 3 times, `limit` 1 to 5 (default 3), `date` today to 7 days ahead (400 `invalid_date`), `lat` and `lng` together (422 `invalid_location`). Answers `{ items, reason }`: each item has `shop`, `services`, `total_poisha`, `total_minutes`, `has_offer` and up to 4 free `slots`; `reason` is null or `no_service_match`, `no_shop_in_area`, `over_budget`, `no_free_slot`. Ratings are not used. See `docs/assistant.md` |
| C-08 | `GET /me/notifications` | any role | Filter: `unread_only`. Answer also has `unread` (all unread of the user). Newest first |
| C-08 | `GET /me/notifications/unread-count` | any role | `{ unread }`, for the bell icon |
| C-08 | `PUT /me/notifications/{id}/read` | any role | Own notifications only; someone else's id answers 404 `notification_not_found` |
| C-08 | `PUT /me/notifications/read-all` | any role | `{ updated }` |

### Written earlier

| Feature | Endpoint | Who | Notes |
|---|---|---|---|
| C-05, C-07 | `GET, PATCH /me` | any role | Own profile (name, phone, language). The role cannot be changed |
| FR-01.1 | `GET, PATCH /shops/me`, `POST /shops/me/documents`, `DELETE /shops/me/documents/{id}`, `POST /shops/me/submit` | owner | The first `GET` makes a blank draft shop. Pending and suspended shops are locked; an approved shop can still be edited but not submitted again. Submit lists what is missing (licence, map pin) |
| FR-01.2 | `GET, POST /shops/me/services`, `PATCH /shops/me/services/{id}`, `POST /shops/me/services/images` | owner | `PATCH` is partial (also `is_active`). Pictures: JPG, PNG or WebP, 2 MB, at most 3 per service |
| FR-01.3 | `GET, POST /shops/me/offers`, `PATCH /shops/me/offers/{id}`, `POST /shops/me/offers/{id}/end` | owner | Percent 1 to 90 or a money discount below the price; ending a running offer sets its end to now |
| FR-01.4 | `GET /shops/me/media`, `POST /shops/me/media/images`, `PATCH, DELETE /shops/me/media/images/{id}`, `POST /shops/me/media/images/{id}/move`, `PUT /shops/me/media/tour` | owner | At most 10 photos, in display order, and a virtual tour link |
| FR-03.1 | `GET /shops/{id}`, `/services`, `/staff`, `/slots`, `/offers`, `/review` | public | What the booking pages need. Approved shops only (404 `shop_not_found`). `/slots` is in `docs/slots.md`; `/review` prices a booking in progress and saves nothing |
| FR-03.3 | `POST /bookings`, `GET /bookings/{id}`, `POST /bookings/{id}/pay` | customer | Create (the server prices it; 409 `slot_taken`), receipt, and the **sandbox payment** (no money moves). See `docs/bookings.md` |
| FR-04.2, FR-04.4 | `POST /shops/me/bookings/{id}/accept`, `/reject`, `/cancel`, `/arrive`, `/start`, `/complete`, `/no_show` | owner | `reject` and `cancel` take `{ reason }` and refund everything paid (a record, no gateway). Answers `OwnerBooking`. 409 `invalid_status` when the step does not fit |
| FR-04.4 | `POST /staff/me/bookings/{id}/arrive`, `/start`, `/complete`, `/no_show` | staff | Own bookings only. Staff cannot cancel |
| FR-05.3, FR-05.4 | `POST /internal/jobs/run` | job (no login) | Header `X-Cron-Secret` must equal `CRON_SECRET`. Releases unconfirmed bookings and records no-shows. Called every 10 minutes by `.github/workflows/jobs.yml` |
| FR-06.1, FR-06.2 | `GET /shops/me/queue`, `POST /shops/me/queue/walk-ins`, `/check-in`, `/{entry}/start`, `/finish`, `/remove`; staff: `GET /staff/me/queue`, `POST /staff/me/queue/{entry}/start`, `/finish` | owner, staff | Every call answers with the queue after the change. Waiting times are worked out by the server. See `docs/queue.md` |
| FR-10.1 | `GET /admin/shops`, `GET /admin/shops/{id}`, `POST /admin/shops/{id}/approve`, `/reject`, `/suspend` | admin | `reject` and `suspend` need a `reason` (up to 300). Each decision writes `audit_logs` |
| FR-10.3 | `GET, POST /admin/plans`, `PUT /admin/plans/{id}`, `PUT /admin/plans/{id}/active`, `PUT /admin/shops/{id}/plan` | admin | Commission and subscription plans, and giving a shop a plan. The plan is only recorded; nothing takes the commission from money yet. See `docs/plans.md` |

Sorting of the booking lists: newest start time first.

## Extra error codes

| Code | Status | Meaning |
|---|---|---|
| `phone_taken` | 409 | Another staff member of the shop has this phone |
| `email_taken` | 409 | This email already has an account |
| `auth_unavailable` | 502 | Supabase Auth could not be reached |
| `auth_not_configured` | 500 or 503 | The backend has no Supabase settings |
| `profile_missing` | 502 | A new login has no profile row |
| `shop_not_found` | 404 | The owner has no shop yet |
| `invalid_range` | 400 | `date_from` is after `date_to` |
| `staff_not_found` | 404 | The staff login is not linked to a staff member |
| `staff_inactive` | 403 | The staff account was switched off by the owner |
| `notification_not_found` | 404 | The notification does not exist or is not the user's |
| `change_window_closed` | 409 | The customer cancels or reschedules too late (inside the shop's `cancellation_window_hours`) |
| `same_time` | 400 | The new time of a reschedule is the booking's current time |
| `slot_taken` | 409 | The time is no longer free for this booking |
| `invalid_status` | 409 | The step does not fit the current status (of a booking, queue entry, shop or complaint) |
| `hold_expired` | 409 | The 15 minute hold of an online payment ran out |
| `unknown_service` | 400 | A chosen service is not the shop's, or is switched off |
| `staff_cannot_do` | 400 | The chosen staff member does not do every chosen service |
| `entry_not_found` | 404 | The person is not in the queue (or is in another shop's) |
| `already_in_queue` | 409 | The booking is already in the queue |
| `staff_busy` | 409 | The staff member already serves someone |
| `name_taken` | 409 | Another commission plan has this name |
| `plan_inactive` | 409 | Only an active plan can be given to a shop |
| `plan_not_found` | 404 | The plan does not exist |

## Sending a notification (C-08, for backend features)

There is no endpoint to create a notification. A feature calls `notify()` as the last step of its request:

```python
from ..notifications import notify

notify(conn, customer_id, "booking_confirmed",
       {"shop_name": shop["name"], "service_name": service_name}, booking_id=booking_id)
```

It stores the in-app row, emails the user (Bangla or English, by `preferred_language`) and sends an SMS for `confirm_request` and `queue_turn_near` through a fake adapter that only writes to the log. Email and SMS failures are logged and never break the request. Params used by the texts: `shop_name`, `service_name`, `amount` (taka), `position`, `minutes`. The queue types also carry `entry_id`, which is how the server tells each queue entry only once (`docs/queue.md`). Emails are only written to the log until `EMAIL_BACKEND=smtp` and the `SMTP_*` and `EMAIL_FROM` values are set in `backend/.env`.
