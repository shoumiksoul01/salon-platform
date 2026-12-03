# Test checklist

Manual checks for the whole app, to run in a browser with the real API (`VITE_API_URL` set) before the
demo. The automated tests are separate: the backend tests (`python -m pytest -q` in `backend/`, run by CI on a
real PostgreSQL) and `npm run lint` and `npm run build` in `frontend/`. Tick a line only after you saw the
expected result. Write what you saw in the "Notes" line when it differs.

## 0. Before you start

- [ ] The API answers: `GET /health` gives `{"status":"ok"}`, and `/docs` opens.
- [ ] The frontend uses the API (a shop list loads from the database, not the demo shops).
- [ ] You have four logins: a customer, an owner, a staff member (made by the owner, see 3) and an admin (set one `profiles` row to `admin`).
- [ ] One approved shop exists, with opening hours, a map pin, at least two services, and a staff member who does them.
- [ ] GitHub CI is green on the latest commit, and the Cloudflare build finished.

## 1. Accounts (C-01 to C-06)

- [ ] Register with an email, enter the 6-digit code, and you are logged in. A wrong code shows an error, not a crash.
- [ ] Log out, log in again, reload the page: you stay logged in.
- [ ] Reset the password with the emailed code, then log in with the new password.
- [ ] A customer who opens `/owner`, `/staff` or `/admin` is sent away. A visitor who is not logged in is sent to log in.
- [ ] Each role lands on its own home after login (`/me`, `/owner`, `/staff`, `/admin`).

## 2. Language and layout

- [ ] The language switch changes every page between English and Bengali, and the choice is still there after a reload and a new login.
- [ ] At 360 px wide, no page needs sideways scrolling, and the buttons are easy to tap.
- [ ] In mock mode, `?mock=empty` and `?mock=error` show the empty and error states (development only).

## 3. Owner setup (FR-01)

- [ ] Fill in the shop form, save, reload: the data is still there.
- [ ] Upload a licence document and submit. A shop without a licence or map pin is refused with a clear list of what is missing.
- [ ] After submitting, the form is locked. As the admin, approve it (see 9): the owner sees "approved".
- [ ] Add, edit and switch off a service. Add an offer, end it.
- [ ] Add photos, move one, remove one, set a virtual tour link.
- [ ] Add a staff member with an email you can open: the person gets an email. Set the password from the email page, log in as staff.
- [ ] Change the staff member's weekly hours, a break and time off. The free times for booking change.

## 4. Discovery and booking (FR-02, FR-03)

- [ ] Home shows nearby shops and the featured offers.
- [ ] Search by name, area or a service. Filter by gender category, rating, price, offer and open now. Sort by distance, rating and price.
- [ ] The shop page shows services, offers, photos, reviews and the virtual tour.
- [ ] Book a haircut with **pay at shop**: choose the services, a staff member (or anyone), a day and time, review the price (the best offer is applied), confirm. The receipt shows the booking.
- [ ] Book with a **deposit** (sandbox payment): the receipt says what was paid and what is left for the shop.
- [ ] Try to book the same staff member at the same time in a second browser: the second customer gets "slot taken".
- [ ] A shop that approves bookings keeps a new booking `pending` until the owner accepts it.

## 5. Handling bookings (FR-04, FR-05)

- [ ] The customer sees the booking under My bookings. The owner sees it under Bookings.
- [ ] Owner: accept one request and reject another with a reason. The customer is notified, and a paid booking that is rejected is refunded.
- [ ] Owner and staff: arrive, start, complete. Completing a pay-at-shop booking records the payment at the shop.
- [ ] Owner: mark a late booking as a no-show. Owner: cancel a confirmed booking with a reason; the customer gets what they paid back.
- [ ] Staff see only their own bookings and cannot cancel.
- [ ] Customer: reschedule and cancel. Inside the shop's change window both are refused.
- [ ] Owner asks "are you coming?" and the customer confirms. The owner list shows the answer.
- [ ] Scheduled jobs: in GitHub, Actions, "Scheduled jobs", Run workflow. A booking that starts within 30 minutes and was asked but not confirmed is released (the customer is told); a booking still `confirmed` 30 minutes after its start becomes a no-show.

## 6. Live queue (FR-06)

- [ ] Owner adds a walk-in, then checks in a booked customer (the booking becomes `arrived`).
- [ ] Positions and waiting times look right: with one staff member, each person waits about the service time of those ahead.
- [ ] Start and finish a person. A booked customer's booking follows (`in_service`, `completed`). Removing a waiting person does not change their booking.
- [ ] A staff member sees their own people and the ones nobody was chosen for, and can start and finish them but not remove them.
- [ ] The customer sees their place, the people ahead and the estimated wait, and the page updates by itself within about 10 seconds.
- [ ] A customer with an account who is number 1 or 2 gets "your turn is close" once (app and email). A far-back customer gets "the wait changed" when the wait moves by 10 minutes or more. A walk-in gets nothing.

## 7. Reviews and moderation (FR-08, FR-10.2)

- [ ] After a completed visit the customer writes a review once. The shop rating changes.
- [ ] The owner replies to the review, and reports a review to the admin (a reason is needed).
- [ ] The customer files a complaint about a finished or cancelled booking.
- [ ] Admin moderation shows the report and the complaint. Keep or hide the review (the rating is recalculated). Start, resolve and reject a complaint with a resolution. Each decision appears in the audit list.

## 8. Dashboards and reports (FR-09, FR-10.4)

- [ ] Owner dashboard: today's counts and earnings, upcoming bookings, the people waiting, the most booked services. The numbers match the bookings you made.
- [ ] Owner reports: choose a period, see the report, download the CSV and open it in Excel.
- [ ] Admin dashboard: totals, the last months and the top shops are sensible. Pay-at-shop money is not in the revenue (only online payments are).

## 9. Admin (FR-10)

- [ ] Shop approvals: approve a pending shop, reject one with a reason, suspend an approved one with a reason. The owner sees the reason.
- [ ] Plans: add a commission plan and a subscription plan, edit one, switch one off. A duplicate name is refused.

## 10. Notifications (C-08)

- [ ] The bell shows the unread count. Mark one as read, and mark all as read.
- [ ] The text is right in both languages, and the emails arrive in the user's language (when email sending is switched on).

## 11. What is simulated (say so in the report and the demo)

- Deposit and full payment: a sandbox. No money moves and no gateway is called.
- Refunds: records only.
- SMS: written to the log, not sent.
- Commission plans: recorded on the shop, no commission is taken.

Notes:
