<div align="center">

# Salon & Parlour Booking Platform

**Find a salon, book a slot, skip the wait.**
A bilingual (English / বাংলা) booking platform for salons and parlours in Bangladesh.

[Live demo](https://salon-platform.sheikhshoumik64.workers.dev/) · [Simulated parts](docs/simulated-parts.md) · [Demo script](docs/demo-script.md) · [API conventions](docs/api-conventions.md) · [Workflow](docs/workflow.md)

![React](https://img.shields.io/badge/React-Vite%20%2B%20TypeScript-61dafb?style=flat-square)
![FastAPI](https://img.shields.io/badge/FastAPI-Python-009688?style=flat-square)
![Supabase](https://img.shields.io/badge/Supabase-Auth%20%2B%20Postgres-3ecf8e?style=flat-square)
![Languages](https://img.shields.io/badge/UI-English%20%7C%20%E0%A6%AC%E0%A6%BE%E0%A6%82%E0%A6%B2%E0%A6%BE-c9a84c?style=flat-square)
![Cost](https://img.shields.io/badge/hosting-zero%20cost-brightgreen?style=flat-square)

</div>

---

## Why this exists

Many salons and parlours in Bangladesh still take bookings by phone calls, Facebook messages and walk-ins. That leads to double bookings, missed appointments, long waits and no clear view of prices or quality. This platform puts the whole flow in one place:

- **Customers** find nearby shops, see real availability, pay and follow a live queue.
- **Shop owners** run services, staff, bookings and walk-ins from a phone.
- **Staff** see their own bookings and update status with a few taps.
- **Administrators** approve shops, moderate reviews and oversee the platform.

It is our final-year project (B.Sc. Software Engineering, Daffodil International University), and everything is built on free tiers.

## Features

| Area | What you can do |
|---|---|
| **Discovery** | Nearby shops in a list or on a map, search and filter by price, rating, distance, gender category, offers and open-now, shop gallery and virtual tour |
| **Booking** | Choose one or more services and a staff member, pick a free slot, apply an offer, confirm. Double booking is blocked by the database itself |
| **Booking management** | Upcoming and past bookings, reschedule, cancel, owner accept or reject, status updates (arrived, in service, completed, no-show) |
| **Arrival confirmation** | The customer confirms before the visit; unconfirmed slots are released; repeated no-shows get a warning |
| **Live queue** | Online and walk-in customers in one queue, with the number ahead and an estimated wait |
| **Payments** | Pay at shop is real. Deposit and full payment through bKash, Nagad or card are a **labelled sandbox**: the booking is confirmed but no money moves and no gateway is called. Receipts, and refund records when a booking is rejected or cancelled |
| **Reviews** | Star ratings after a completed visit, with replies from the shop |
| **Owner tools** | Shop profile and documents, services, offers, staff schedules, dashboard and downloadable reports |
| **Admin tools** | Shop approval and suspension, review and dispute moderation with an audit log, commission plans, platform analytics |
| **Smart booking assistant** | A chat window on the public and customer pages. It asks a few fixed questions (service, for whom, where, budget, day and time), shows the 3 best shops with free times, and books a pay-at-shop slot after a confirmation step. It also answers 15 common questions in English and Bengali. Rule-based, no AI model (see [docs/assistant.md](docs/assistant.md)) |
| **Language** | Full English and Bengali interface, saved per user |

## Project status

All pages are built and every page now talks to the real API when `VITE_API_URL` is set. Without it the frontend falls back to mock data, so the live demo keeps working. The backend has tests for every endpoint; CI runs them against a real PostgreSQL.

| Area | Status |
|---|---|
| Register, email OTP, login, reset password, session, route guards | **Real**, through Supabase Auth |
| Shop setup and documents, services, offers, photos and virtual tour, staff and availability | **Real** |
| Discovery: nearby shops, search and filters, featured offers, shop details | **Real** |
| Booking: options, free slots, price review, create, receipt, owner accept or reject, status updates, customer cancel and reschedule | **Real** (see [docs/bookings.md](docs/bookings.md)) |
| Arrival confirmation, release of unconfirmed slots, no-shows | **Real**; the two jobs run every 10 minutes (GitHub Actions calls the deployed API) |
| Live queue for owner, staff and customer, waiting times, "your turn is close" and "the wait changed" | **Real** (see [docs/queue.md](docs/queue.md)) |
| Reviews, owner replies, review reports and complaints, admin moderation with an audit log, shop approval | **Real** |
| Notifications | **Real** in the app and by email; SMS goes through a fake adapter that only writes to the log |
| Owner dashboard and reports, admin dashboard numbers | **Real** |
| Commission and subscription plans | **Real API** ([docs/plans.md](docs/plans.md)); a plan is recorded on a shop, but no commission or fee is taken from any money |
| Smart booking assistant (chat) | **Real**, rule-based: the ranking is ordinary code and the answers are fixed texts, no AI model and no external service. It books **pay at shop only**, through the normal booking endpoint, and does not use ratings. Hide it with `VITE_ASSISTANT=off` ([docs/assistant.md](docs/assistant.md)) |
| Online payments (deposit and full) | **Simulated.** A sandbox call confirms the booking and writes a payment row. No money moves; a real SSLCommerz integration was left out for time |
| Email sending | Real for sign-up codes (Brevo); other emails are written to the log until `EMAIL_BACKEND=smtp` is set |

## Not built or simulated, on purpose

- Real payments through SSLCommerz (deposit and full payment are the sandbox above). Refunds are records, not gateway calls.
- Taking the commission or monthly fee from money (plans exist; nothing uses them yet).
- SMS delivery (logged only).
- The optional smart features in `ml/` (recommender, sentiment, no-show prediction). The chat assistant is built, but it is rule-based and not an AI chatbot.
- Realtime updates: the queue pages ask the server again every 10 seconds.

## Tech stack

| Layer | Choice |
|---|---|
| Frontend | React, Vite, TypeScript, React Router, CSS Modules with design tokens, `react-i18next` |
| Maps | Leaflet and OpenStreetMap (no API key) |
| Backend | FastAPI (Python) |
| Database and auth | Supabase Postgres and Supabase Auth |
| Email | Brevo SMTP (6-digit codes) |
| Payments | Sandbox only: no gateway is called and no money moves (see [docs/simulated-parts.md](docs/simulated-parts.md)) |
| Hosting | Cloudflare (frontend), Render free tier (backend, sleeps when idle; the first request can take about 50 seconds) |

Design notes: a dark and gold theme, mobile first (designed at 360 px), loading, empty and error states on every page, and a bilingual interface from the first page.

## Getting started

You need Node 24.14.1 and, for the backend, Python 3.14 locally (the Render deploy uses 3.12.8).

```bash
git clone https://github.com/shoumiksoul01/salon-platform.git
cd salon-platform/frontend
npm install
```

Create `frontend/.env` with your own Supabase project values. Use the publishable key only, never the secret key:

```
VITE_SUPABASE_URL=https://your-project-ref.supabase.co
VITE_SUPABASE_ANON_KEY=your-publishable-key
```

```bash
npm run dev
```

The app runs without these keys, but register, OTP and login need them. Restart the dev server after changing `.env`.

**Useful commands**

```bash
npm run lint     # ESLint
npm run build    # type-check and production build
```

**Mock states.** Pages that use mock data support `?mock=empty` and `?mock=error` in the address during development, so you can see their empty and error states.

**Backend** (FastAPI, needs Python 3.14 and the Supabase project values):

```bash
cd backend
py -3.14 -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements-dev.txt
copy .env.example .env
uvicorn app.main:app --reload
```

Fill `backend/.env` (never commit it): `DATABASE_URL` (the Supabase **session pooler** string), `SUPABASE_URL`, `SUPABASE_SERVICE_ROLE_KEY`, `SUPABASE_JWT_SECRET` (only for older projects), `FRONTEND_ORIGIN`, `CRON_SECRET` (for the scheduled jobs), and the optional `EMAIL_BACKEND` and `SMTP_*` values. Then open `http://127.0.0.1:8000/health` (`{"status":"ok"}`) and `http://127.0.0.1:8000/docs`. To use it from the frontend, set `VITE_API_URL=http://localhost:8000` in `frontend/.env`.

**Database.** The schema is `docs/schema.sql`; the migrations are in `supabase/migrations`. Apply them to your own Supabase project in file order.

**Backend tests** run against a real PostgreSQL, because the double-booking rule lives in the database. They wipe the database they use, so use an empty throwaway one whose name contains `test`, never the Supabase project:

```bash
createdb salon_test
set TEST_DATABASE_URL=postgresql://postgres:postgres@localhost:5432/salon_test
python -m pytest -q
```

CI runs the same tests on GitHub (see `.github/workflows/ci.yml`). A manual check list for the whole app is in [docs/test-checklist.md](docs/test-checklist.md).

## Repository layout

```
salon-platform/
├── frontend/   React app: pages, layouts, components, api modules, mocks, locales
├── backend/    FastAPI service
├── ml/         optional smart features (kept empty until the core works)
└── docs/       API conventions, workflow, schema, bookings, slots, queue, plans, test checklist, simulated parts, demo script
```

Every page talks to a feature module in `frontend/src/api/`. Each module switches between mock and real data in one place, so wiring a page to the backend only swaps that module.

## Team contributions

Both of us work in this one repository and commit straight to `main` from our own GitHub accounts, in small steps, one commit per change. The numbers change daily, so they are not written here: run `git shortlog -sn --no-merges`. We review each other's commits after they are pushed. The rules are in [docs/workflow.md](docs/workflow.md), and a day-by-day log up to 7 December is in [JOURNAL.md](JOURNAL.md).

### Sk. Shoumik Haque ([@shoumiksoul01](https://github.com/shoumiksoul01)), repository owner

- **Setup:** repository, `.gitignore`, the `frontend`, `backend` and `ml` folders, the Vite React TypeScript app, the FastAPI backend with a `/health` endpoint, the workflow rules.
- **Design system:** design tokens, the dark and gold theme, bilingual setup (English and Bengali), the router, the shared component kit (buttons, forms, cards, modal, toast, tables, tabs, pagination).
- **Public site:** Home page with a video hero, shop results with list, map and filters, shop details with gallery and virtual tour, the For Shop Owners page.
- **Accounts:** register, email OTP and login wired to Supabase Auth (with Brevo email), reset password page.
- **Booking journey:** choose services and staff, pick a day and time (with staff names, next free day and time groups), review the booking, payment choice and booking confirmation.
- **Deployment:** the Cloudflare Pages deploy.
- **Accounts, completed:** session, log out, reset password with Supabase, route guards for every role, the profiles table and signup trigger.
- **Backend:** public shop, services, staff and slot endpoints; creating a booking with prices and offers and the double-booking rule; the receipt and the sandbox payment; services and offers; accept, reject and status updates with refund records; the scheduled release and no-show jobs; the live queue, waiting times and the turn and wait notifications; customer reviews; discovery search, filters and shop details; admin shop approval, moderation with an audit log, the platform dashboard and commission plans.
- **Frontend:** the receipt and admin pages, and wiring each of these pages to the real API.
- **Deployment:** CI, the scheduled-jobs workflow and the deploy (see `git log --author=Shoumik` for every commit).

### Somrat Sheikh (Shomrat), collaborator

- **Setup:** collaboration workflow, API conventions (`docs/api-conventions.md`), the Node version file.
- **Layouts and shared components:** customer, owner and staff layouts, language switcher, map picker, status badge, weekly schedule editor, queue entry card.
- **Customer panel:** profile and language, my bookings with reschedule, cancel, confirm arrival and review dialogs, live queue, notifications.
- **Owner panel:** shop setup and documents, dashboard, services and offers, staff and availability, bookings, live queue.
- **Mock data:** fixtures for bookings, queue, notifications and staff schedules.
- **Backend and wiring:** the core schema and storage migrations, the token check and shop setup API with documents, profiles and the saved language, photos and the virtual tour, staff with their own logins and availability, the booking lists for customer, owner and staff, notifications by app and email, nearby shops and the public shop media, asking and confirming arrival, the owner dashboard, booking and earnings reports with a CSV download, and owner reviews with replies, each with tests and its page wired to the real API (`git log --author=Somrat`).

### Check the numbers yourself

Commit counts per person come straight from Git:

```bash
git shortlog -sn --no-merges
git log --oneline --author="Somrat"
git log --oneline --author="Shoumik"
```

## Project journal

[JOURNAL.md](JOURNAL.md) lists what each of us did, day by day, with the commit hashes.

## Contributing and conventions

- Commit messages follow `type(scope): short description`, for example `feat(ui): owner live queue`.
- Use design tokens only, never raw colours. Never commit `.env` files or keys.
- All text lives in `frontend/src/locales/en` and `frontend/src/locales/bn`, with identical keys in both.
- API rules (snake_case JSON, UUID ids, UTC times, money in integer poisha) are in [docs/api-conventions.md](docs/api-conventions.md).

## Roadmap

Done: the UI, the backend and database for every feature in the table above, the wiring of every page, the deploy (Cloudflare, Render, Supabase, GitHub Actions jobs) and a full check with real data on 7 December.

Left for the final days: demo data, the report text, and cleaning up test accounts before the demo. After that, if time allows: real SSLCommerz payments, taking the commission from money, realtime queue updates.

## Acknowledgements

Built at Daffodil International University, Dhaka. Map data from OpenStreetMap contributors.
