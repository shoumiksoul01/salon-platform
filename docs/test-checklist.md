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
- [ ] Shops page cards: every card has a cover photo, or a gold block with the shop's first letter. A shop with no reviews shows a gold "New" badge instead of "No reviews yet"; a shop with reviews shows the star rating and count. Cards in one row have the same height.
- [ ] Shops page quick filters: the row on top has Men, Women, Men and women, Open now and Has an offer. Pressing one turns it on (gold with a check mark) and the list changes; pressing it again turns it off. Pressing Men and then Women switches from one to the other. "Sort by" and the List/Map buttons sit in the next row.
- [ ] Shops page "More filters": the button opens rating, distance and starting price (closed by default, also on a wide screen). The number on the button counts the filters set inside it. Choose "4 stars and up": a gold chip "4 stars and up ×" appears under the toolbar. Pressing the × removes only that filter. "Clear filters" removes every filter but keeps the search words and the List/Map choice. A search word also shows as a chip with a ×.
- [ ] Shops page at 360 px: the quick buttons wrap onto more lines, nothing goes off the screen, and every button is easy to tap. Switch to Bengali: the new texts (New, More filters, the chips) are in Bengali. Copy the address with filters in it, open it in a new tab: the same buttons are on.
- [ ] Look: shops for women have a soft rose "Women" badge on the shops page, the home page and the shop page; "Men" and "Men and women" stay grey. On the shops page the "Women" quick button turns rose when on, the others turn gold. The brown strip under the menu on the shops page and the "For shops" page now fades into the dark page with a soft gold glow instead of ending in a hard edge.
- [ ] Shops with no photo (home, shops page and the assistant's cards): the picture area is dark gold with a faint pattern of small scissors and the shop's first letter in gold on top. The letter is easy to read.
- [ ] Receipt animation: when the receipt opens, a ring draws itself and then a tick draws inside it (green) at the top of the ticket. While the shop has not answered yet the ring is amber with a clock hand instead of a tick. With "reduce motion" on in the system, the finished picture shows at once without moving.
- [ ] Service icons: on the booking page (choose services) and on the shop page each service has a round gold icon picked from its name (Haircut: scissors, Beard: razor, Facial: face, Manicure: nail polish, Hair colour: drop, Hair spa: leaf, Bridal makeup: lipstick, Blow dry: dryer, anything else: a star). The home page search buttons and the assistant's service buttons have the same small icons. Bengali names get icons too, for example চুল কাটা.
- [ ] Shop page top: a shop with a cover photo shows the photo behind the name with a dark fade, and the name, rating, open/closed chip, description and Book now stay easy to read (also at 360 px). A shop without a photo shows the gold glow with a faint scissors pattern on the right. In the photos section, pressing the big photo opens it in a window with Previous and Next buttons and a Close button (Escape also closes it). The small photos are one strip that scrolls sideways.
- [ ] Stars: ratings on the home and shops cards, in the shop page header and on each review show five drawn stars, gold for the rating and grey for the rest, with a part of a star filled for decimals (4.6 shows four full stars and most of the fifth). The owner's reviews page uses the same stars. Reviews already show the customer's first letter in a gold circle. The rating is still written as a number next to the stars.
- [ ] Empty screens: "No shops match", "No bookings yet", no notifications, shop not found and the empty parts of the home page show a small gold drawing (hand mirror, scissors and a spark) above the title. Admin and owner tables keep the plain empty box.
- [ ] Home page scroll: scroll down slowly in Chrome. Each section (How it works, Shops near you, Featured offers) fades and slides up a little as it comes into view. Nothing stays hidden, and a section that is already on screen when the page opens is shown at once. With "reduce motion" on in the system, nothing moves. In a browser that does not support it the page simply shows as before.
- [ ] Header and footer: on any public page except the home page, scroll down a little. The header becomes slimmer, a bit see-through with a soft blur, and the name gets smaller; scrolling back to the top restores it, with no flicker. The footer has the name and line on the left and two columns, Explore (Find shops, For shop owners, and Log in / Sign up only when logged out) and Company (About, Terms, Privacy). At 360 px the two columns sit side by side under the name. Both languages show the column titles.
- [ ] Admin dashboard charts: the two monthly bar charts (bookings and revenue) have gold gradient bars with rounded tops and a soft glow, a dashed grid, and a faint gold band behind the bar you point at. The numbers in the tooltip and in the table under the chart are unchanged. The two charts look the same and do not affect each other.
- [ ] Mouse pointer (computer with a mouse): over the page the pointer is a small pair of slightly open gold scissors with a dark outline; over links, buttons, filter buttons, selects, labels and checkboxes it snaps shut. The click point is the tip of the blades. In a text box the normal text cursor shows, and over a disabled button it shows the usual "not allowed" sign. Check the home page, the shops page, the chat window and the admin pages. A phone has no pointer, so nothing changes there.
- [ ] Glass navbar: scroll down any page and the top bar stays in place and turns to frosted glass (dark, blurred, thin light edge), so you can see the page colours faintly through it. On the home page the bar is clear over the video at the top, stays on screen while you scroll, and becomes glass once you move. Open the phone menu on the home page: it turns solid. The customer and admin top bars use the same glass.
- [ ] Card glow (mouse): move the mouse over a shop card, an offer card or a service card. A soft gold light follows the pointer inside the card and the edge glows gold near the pointer. It fades out when you leave. Nothing shows on a phone, and nothing when the computer is set to reduce motion. Cards should still be fully clickable.
- [ ] Smooth page change: click a shop card (shops page or home page). The page fades quickly, and the card's photo grows into the photo at the top of the shop page. Cards without a photo just fade. Press the browser Back button: the page changes normally. In a browser without this feature, or with reduced motion on, the page changes instantly as before. Check that every shop card still opens the right shop.
- [ ] README on GitHub: open the repository front page. The gold scissors banner shows at the top, the badges load (CI badge shows passing), the three diagrams (booking steps, booking life, architecture) are drawn, and the status table, backend, database and test sections open and close. All links in the top bar and the docs table open the right place. The page reads well on a phone too.
- [ ] The shop page shows services, offers, photos, reviews and the virtual tour.
- [ ] Book a haircut with **pay at shop**: choose the services, a staff member (or anyone), a day and time, review the price (the best offer is applied), confirm. The receipt shows the booking.
- [ ] Book with a **deposit** (sandbox payment): the receipt says what was paid and what is left for the shop.
- [ ] Try to book the same staff member at the same time in a second browser: the second customer gets "slot taken".
- [ ] A shop that approves bookings keeps a new booking `pending` until the owner accepts it.

- [ ] Home page: under the search box, the shortcut buttons (Haircut, Facial, Beard trim, Manicure, Mirpur, Dhanmondi, Gulshan, Banani) open the shop list with that search. "Not sure? Ask our assistant" opens the chat (it is not shown when `VITE_ASSISTANT=off`).
- [ ] Home page: the shop cards show the cover photo, and a gold block with the first letter when the shop has none. "How it works" shows three steps, in English and Bengali.
- [ ] Receipt (after any booking): the top is a ticket with a coloured header (green when confirmed, amber while waiting for the shop), the shop name, the time in large gold letters with the day under it, and a dashed tear line with a notch on each side. Under the line the booking number is shown large. Services and payment cards are below, as before. At 360 px width nothing is cut off. "Print receipt" still prints a clean page.
- [ ] Bangla digits: switch to Bengali and open the receipt, My bookings and a shop page. Times, prices, durations ("৯০ মিনিট") and counts show Bangla digits. The booking number and the phone number keep Latin digits. The example texts in forms (phone number, price hint) still show 0-9 so people type the right characters. Switch back to English: all digits are 0-9.
- [ ] Scissors loader: open the shops page, the home page or a shop page with the server asleep (or throttle the network to "Slow 3G" in the browser tools). The grey boxes show first. After about 3 seconds a pair of scissors snips with "Waking up the server..." under it. A fast load never shows the scissors. With "reduce motion" turned on in the system, the scissors stand still.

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

## 11. Assistant (chat window)

Needs the 20 demo shops (`seed_shops.py`) and the customer login. The round gold button is at the bottom right of every public and customer page, and is not shown to owners, staff or admins.

- [ ] Open the site and press the round button. The panel opens with a greeting and two buttons, "Find and book a salon" and "Ask a question". Nothing was sent to the server yet (check the Network tab). Escape closes it and focus returns to the round button.
- [ ] Find flow: choose Haircut, Men, Mirpur, under 500 taka, Tomorrow, Evening. Up to 3 shop cards appear, each with the services, the total price and up to 4 time buttons, all inside the evening window (17:00 to 21:00). No rating is shown on a demo shop. "View shop" opens the shop page.
- [ ] Ranking: the same answers always give the same order. Choosing "Use my location" (allow it) shows a distance on the cards; refusing it gives a polite message and the chat goes on.
- [ ] Reasons: ask for a service no shop has (for example a word like "tattoo") and read "No shop offers all of these services". Pick an area with no shop and read the area message. Use a very small budget and read the budget message. Pick a time with nothing free and read the "nothing is free" message. Each one offers a way to fix it.
- [ ] Not logged in: tap a time and see the summary. Instead of "Confirm booking" there is a "Log in to book" button. After logging in as a customer and coming back, the answers are still there.
- [ ] Logged in as an owner, staff or admin (the widget is hidden there; open a public page while logged in as one of them): the chat says only customer accounts can book.
- [ ] Logged in as a customer: tap a time. The summary shows the shop, services, time, "Anyone who is free", the price from the server (with the offer, if any) and "Pay at shop". A shop that needs approval says the booking will wait.
- [ ] Press "Confirm booking". "Booked" appears with a link to the receipt, and the receipt page opens. The booking is in the customer's list, and in the owner's bookings list (confirmed, or pending when the shop approves bookings). The saved conversation is cleared.
- [ ] `slot_taken`: open the same chat in two browsers, tap the same time in both, confirm in the first, then in the second. The second says the time was just taken and shows the other times.
- [ ] A shop that does not allow pay at shop shows a button to the shop page instead of a confirm button.
- [ ] Ask a question: press each of the 15 buttons and read the answer in English. Type "how do I cancel" and "deposit"; the right answer comes. Type nonsense; the chat says it has no answer and shows the buttons again.
- [ ] Typing mistakes: type "cancle my booking". The chat says it has no answer, then "Did you mean one of these?" with the cancel button. A link "About this platform" opens the About page. Nonsense gives no suggestions, only the link and the buttons.
- [ ] Greeting: the first message starts with "Good morning!", "Good afternoon!", "Good evening!" or "Hello!" for the Dhaka time of day, in both languages.
- [ ] After a booking: the screen shows "View receipt", "Book another" (starts the questions at once) and "Ask a question" (opens the FAQ).
- [ ] Areas: pick Gulshan once, press Restart, go to the area question again. Gulshan is the first button.
- [ ] Switch to Bengali and repeat a few: press a button, and type Bengali words such as "বাতিল" and "রিভিউ". The panel, the buttons and the answers are all Bengali.
- [ ] Layout: at 360 px width the chat fills the whole screen (the round button is hidden while it is open, Close works), and the cards do not shrink. On a desktop it is a panel at the bottom right. The questions show "Step 1 of 5" to "Step 5 of 5" with a thin gold bar, the assistant's messages have a small round icon, and three dots move while it looks for shops. On a desktop it does not cover the whole page. Tab reaches every button in a sensible order.
- [ ] Shops without a photo (15 of the 20 demo shops): the card has a gold block with the shop's first letter instead of a photo.
- [ ] Scrolling: the step bar stays at the top and the Back button stays at the bottom with a soft fade above it. In the FAQ the question box stays at the bottom. A new answer or the shop cards scroll into view by themselves. A small line at the bottom says the assistant is rule-based, with no AI model.
- [ ] Touch: buttons are easy to tap on a phone, and a chosen button shows a check mark next to its text.
- [ ] Restart: the restart button is visible at every step and starts again from the two buttons. Reload the page in the middle of the flow: the chat comes back where it was (same tab).
- [ ] Kill switch: build the frontend with `VITE_ASSISTANT=off` (Cloudflare setting, then a new build). The round button is gone on every page, and the rest of the site works as before.

## 12. What is simulated (say so in the report and the demo)

- Deposit and full payment: a sandbox. No money moves and no gateway is called.
- Refunds: records only.
- SMS: written to the log, not sent.
- Commission plans: recorded on the shop, no commission is taken.
- Assistant: rule-based (no AI model), books pay at shop only, does not use ratings.

Notes:
