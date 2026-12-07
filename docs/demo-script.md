# Demo script

About 10 minutes. Live site: https://salon-platform.sheikhshoumik64.workers.dev

## Before you start (5 minutes ahead)

1. Open `https://salon-platform-api-nlzj.onrender.com/health` once. The free server sleeps, and the first call takes about 50 seconds. Wait for `{"status":"ok"}`.
2. Open three browser windows (one normal, two private) so you can stay logged in as three roles: customer, owner, admin. Staff is optional.
3. Check that the demo shop is approved, has services, hours, a staff member, an offer and photos, and that no test junk is visible on the home page.
4. Demo data: from the `backend` folder with the venv active, run `python -m scripts.seed_demo` (adds shop details, services, staff, an offer, finished and upcoming bookings, reviews with replies, one review report and one complaint for the "Owner Demo" shop; safe to run twice). `python -m scripts.seed_demo --remove` removes the demo bookings again. It does not make photos or accounts.
5. Have the list in [simulated-parts.md](simulated-parts.md) ready for questions.

## Script

| Min | Role | Show | Say |
|---|---|---|---|
| 0 | none | Home page, switch English and বাংলা | The problem: bookings by phone and Facebook, double bookings, long waits. Bilingual from the first page. |
| 1 | customer | Search and filter shops, map view, open the shop, gallery and virtual visit | Real data from Supabase, nearby and filters. |
| 2 | customer | Book a service with a staff member, pick a free slot, apply the offer, choose Pay at shop | The database itself blocks double booking. |
| 3 | customer | Receipt, My bookings | Receipt and booking list. |
| 3 | customer | Book again with Deposit and pay | **Say clearly: this payment is a sandbox. No money moves.** |
| 4 | owner | Owner dashboard, Bookings, accept the request, ask "Are you coming?" | Arrival confirmation. Unconfirmed slots are released by a scheduled job. |
| 5 | customer | Confirm arrival from the notification | Notifications for every role. |
| 5 | owner | Arrived, start, complete | Status steps; staff see only their own bookings. |
| 6 | owner and customer | Live queue: add a walk-in, customer sees position and wait | One queue for online and walk-in customers. Refreshes every 10 seconds. |
| 7 | customer and owner | Leave a review, owner replies | Reviews only after a completed visit. |
| 8 | owner | Reports page, download the CSV | Dashboard and CSV report. |
| 8 | customer and admin | Report the review and file a complaint, then moderate as admin | Moderation with an audit log. |
| 9 | admin | Admin dashboard, shop approvals (a pending shop, open the licence, approve), plans page | Approval flow. Plans are recorded but take no commission. |
| 10 | none | Close with [simulated-parts.md](simulated-parts.md) | What is simulated: online payment and refunds, SMS, plan commission. |

## If something goes wrong

- Page loads forever on the first click: the server is waking up. Wait up to a minute.
- Login or email link fails: check that the Cloudflare address is the Site URL in Supabase, Authentication, URL Configuration.
- A notification email does not arrive: emails go out only if the SMTP values are set on Render; the in-app bell always works.
- A slot says "just taken": someone else holds it. Pick another time.
