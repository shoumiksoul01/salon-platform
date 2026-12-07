# What is real and what is simulated

One page for the report and the demo. Status as of 7 December 2026, checked against the deployed app (Cloudflare frontend, Render API, Supabase database).

## Simulated or partial

| Part | What happens | Why |
|---|---|---|
| Online payment (deposit and full), FR-07.1 and FR-07.2 | A sandbox call (`POST /bookings/{id}/pay`) confirms the booking and writes a payment row. No money moves and no gateway (bKash, Nagad, card) is called. The sandbox payment always succeeds. | A real SSLCommerz integration was cut for time. |
| Refunds, FR-07.3 | A refund is a record in the database (when a booking is rejected, cancelled by the shop or released by the system). No money is returned. | Follows from the payment above. |
| SMS | Messages are written to the server log only. | No SMS provider. |
| Notification emails | Real only if `EMAIL_BACKEND=smtp` and the SMTP values are set on the server; otherwise they are written to the log. Sign-up and reset codes are real (Supabase through Brevo). | Depends on the Brevo sender setup. |
| Commission and plans, FR-10.3 | The admin can create plans, and a plan is recorded on a shop. No commission or fee is taken from any money. There is no admin button to give a shop a plan (only `PUT /admin/shops/{id}/plan`). | Needs real payments first. |
| Repeated no-shows | A warning count is kept. The customer is not restricted. | Left out for time. |
| Profile (C-05) | No profile photo and no in-app password change. Password reset by email works. | Left out for time. |
| Live queue updates | The queue pages ask the server again every 10 seconds. There is no push or realtime channel. | Simpler and free. |
| Smart features in `ml/` | Not built (recommender, sentiment, no-show prediction). | Optional extras. |
| Smart booking assistant (chat) | Rule-based. No language model or AI service is called. Shops are filtered and ranked by ordinary code (`GET /assistant/suggestions`), the questions are fixed, and the FAQ is matched by keywords in English and Bengali and answered with fixed texts. | A model would add delay on the free server and can invent prices or hours. |
| Booking from the assistant | Pay at shop only. The chat never offers deposit or full payment, so the sandbox payment is not used there. If a shop does not take pay at shop, the chat sends the customer to the shop page. The booking goes through the normal `POST /bookings`, with the customer's own login. | Keeps the chat free of the simulated payment steps. |
| Ratings in the assistant | Not used in the ranking. The 20 demo shops have no ratings or reviews, and nothing invented is shown. A card shows a rating only when the shop has at least one review. | Nothing invented is attached to a real salon name. |

## Real

Register with email code, login, reset password, route guards for the four roles; profile and language; shop setup with licence upload and map pin; services, offers, photos and virtual tour; staff with their own logins and availability; discovery (nearby, search, filters, shop details); slot booking with the database blocking double booking; pay at shop; receipt; owner and staff actions (accept, reject, arrive, start, complete, no-show); customer cancel and reschedule; arrival request and confirmation; the two scheduled jobs (GitHub Actions calls the API every 10 minutes); live queue for owner, staff and customer; reviews and owner replies; reports and complaints with admin moderation and an audit log; owner and admin dashboards; CSV report; in-app notifications for every role.

## Free-tier behaviour to mention

- The Render server sleeps when idle. The first request after a quiet time takes about 50 seconds.
- The Supabase project pauses after a week without use.
- Everything runs at zero cost.

## Decisions (7 December 2026)

- **Staff invite (FR-01.5):** kept as built. The owner adds a staff member with an email; the staff member gets the "Reset password" email with a 6-digit code, opens `/reset-password`, enters the email and the code, and sets a password. Checked on the real Supabase on 7 December.
- **Deactivated staff:** no `staff.is_active` check was added to the token check, so a deactivated staff member's session can keep working for up to an hour (the token lifetime). Accepted as a known limit.
- **Reviewer name:** shop details show the reviewer's full name.
- **Schema:** accepted as built: `staff.email`; per-shop booking defaults (deposit 30%, cancellation window 4 hours, confirmation request 2 hours); `payments.refunded_poisha` with a `refunds` table; `profiles.preferred_language`.

## Known limits

- A pending booking whose payment hold has expired stays `pending` until the next booking attempt for that staff member cancels it.
- For "anyone available" the first free person by name is chosen.
- Queue waiting times ignore breaks, time off and working hours. Marking a booking as arrived on the bookings page does not add the person to the queue.
- No notification yet for the arrive, start, complete and no-show steps; the staff member is not told when a booking is moved or cancelled.
- Service pictures that are uploaded but never saved stay in storage; the header can show the old name until the page is reloaded after a profile change.
- Secrets that were shared in chats and screenshots during development were not rotated (accepted risk; the database holds test data only).

## Test data

The database is the shared dev project, and the test accounts and test shops from development were kept.

**Demo shops.** `backend/scripts/seed_demo.py` fills the "Napit Bhai" shop with sample bookings, reviews, a review report and a complaint. `backend/scripts/seed_shops.py` adds 20 more approved shops (5 each in Mirpur, Dhanmondi, Gulshan and Banani), each with its own owner login, opening hours, sample services and one staff member without a login. Both scripts can be run again without making duplicates.

The 20 shops use the names, areas and types (men's, women's or unisex) of real salons, so the listing looks realistic. They are demo entries and are not connected to the salons. Their map pins are approximate, and their services and prices are samples. They have no bookings, reviews or ratings, because nothing invented is attached to a real name. The owner logins use `example.com` addresses and have no password. Photos are added from `backend/scripts/demo_photos/` and are used only for shops where the team has the right to use them.

To remove the 20 shops, their photos and their owner logins, run `python -m scripts.seed_shops --remove` from the `backend` folder.