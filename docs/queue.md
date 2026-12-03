# Live queue (FR-06.1, FR-06.2)

One queue per shop holds the people who are at the shop and not yet served: customers who walked in
(no account) and booked customers who were checked in. The queue lives in `queue_entries` and
`queue_entry_services`. `position` and `estimated_wait_minutes` are worked out on every read and are
not stored. Code: `backend/app/routers/owner_queue.py`, `backend/app/queue_rules.py`.
Frontend: `api/ownerQueue.ts`, `api/staffQueue.ts`.

Every call answers with the queue after the change, so the page shows it without asking again.
The pages ask again every 10 seconds (polling; realtime later).

## Owner (role `owner`)

| Call | What it does |
|---|---|
| `GET /shops/me/queue` | The queue now (`OwnerQueue`, below) |
| `POST /shops/me/queue/walk-ins` `{ customer_name, service_ids, staff_id \| null }` | FR-06.1 a walk-in joins the end. Name 1 to 80 characters; services of the shop that are switched on; `staff_id` optional |
| `POST /shops/me/queue/check-in` `{ booking_id }` | FR-06.1 the booking becomes `arrived` and the customer joins the end of the queue with the booked services and staff |
| `POST /shops/me/queue/{entry_id}/start` | `waiting` to `in_service`; a booked customer's booking becomes `in_service` |
| `POST /shops/me/queue/{entry_id}/finish` | `in_service` to `completed`; the booking becomes `completed` and the unpaid rest is collected at the shop (same as FR-04.4) |
| `POST /shops/me/queue/{entry_id}/remove` | `waiting` to `cancelled`; the booking is not changed |

`OwnerQueue` = `{ entries, finished_today, new_customer_wait_minutes, expected, updated_at }`.
`entries` holds the people being served first, then the people waiting in the order they joined.
Each entry: `id, shop_id, booking_id, customer_id, customer_name, service_ids, staff_id, status,
is_walk_in, position (1 = next, null when not waiting), estimated_wait_minutes, joined_at`.
`finished_today` counts people finished on the Dhaka calendar day. `new_customer_wait_minutes` is
what a person who joins now would wait (0 = a staff member is free). `expected` lists today's
`confirmed` bookings that can be checked in and are not in the queue (`OwnerBooking`, FR-04.1).

## Staff (role `staff`)

`GET /staff/me/queue` and `POST /staff/me/queue/{entry_id}/{start|finish}`. A staff member sees the
people they are serving, then the people waiting for them or for anyone, in queue order (positions and
waits are the shop's). Starting sets the entry's `staff_id` to them. Removing someone stays with the owner.
Answer: `{ staff_id, staff_name, entries (QueueEntry plus service_names), updated_at }`.

## FR-06.2 how the wait is worked out (`queue_rules.py`)

- Every active staff member serves one person at a time.
- A person being served keeps their staff member busy for the rest of the service: the total length
  of their services minus the time since `started_at`, never below zero. A person started with no
  staff member chosen takes the staff member who is free first.
- The waiting people, in the order they joined, each go to the staff member who is free first. A person
  who asked for a staff member waits for that one; a person whose services only some staff do is given only
  to those (if nobody can, any staff member).
- The wait is the time until that staff member is free, rounded up to 5 minutes.
- A shop with no active staff rows is treated as one desk.
- Not considered: breaks, time off and working hours of the staff.

## Errors

| Status | `code` | When |
|---|---|---|
| 400 | `unknown_service` | a service is not the shop's, or is switched off |
| 400 | `staff_cannot_do` | the chosen staff member does not do every chosen service |
| 404 | `shop_not_found`, `booking_not_found`, `staff_not_found`, `entry_not_found` | missing, or another shop's |
| 409 | `already_in_queue` | the booking is already in the queue |
| 409 | `invalid_status` | the step does not fit the status (a booking that cannot arrive now, finishing someone who is not being served, removing someone being served) |
| 409 | `staff_busy` | the staff member already serves someone |

## Notes

- Use "check in" on the queue page for a booked customer. The `arrive` button on the bookings page changes
  only the booking, so that customer does not join the queue.
- Someone removed from the queue keeps the booking status (`arrived`) and cannot be checked in again.
- Nothing clears people left `waiting` from an earlier day; the owner removes them.
- FR-06.3 is the customer's view (below).

## Customer (role `customer`, FR-06.3)

| Call | What it does |
|---|---|
| `GET /me/queue` | The queue the caller is standing in as `MyQueue`, or `null` when they are in none |

A customer is in a queue while they have an entry that is `waiting` or `in_service`. Only booked
customers who were checked in have one (walk-ins have no account). `MyQueue` = `{ shop_id,
shop_name, booking_id, status, position, people_ahead, in_service_count, estimated_wait_minutes,
staff_name, service_names, rows, updated_at }`. `rows` is the whole line (people being served first,
then the waiting ones in order) with `is_you`, `is_walk_in`, `status`, `position` and
`estimated_wait_minutes`, and never a name, service or customer id of anybody else. The numbers
are the ones the owner sees. Code: `backend/app/routers/customer_queue.py`, frontend `api/queue.ts`
(`getMyQueue`), page `pages/customer/MyQueuePage.tsx` (asks every 10 seconds).

## FR-06.4 Telling a customer their turn is close

After every change to the queue (owner check-in, start, finish or remove; staff start or finish) the
server looks at the people waiting. A waiting customer **with an account** who is number 1 or 2
(`TURN_NEAR_POSITION` in `queue_rules.py`) gets one `queue_turn_near` notification: in the app, by
email, and by SMS through the fake adapter (C-08). Its params are `{ shop_name, position, entry_id }`.
The `entry_id` is how the server knows an entry has been told, so a person is told once however often
the line moves, and a person who joins as number 1 or 2 is told when they join. Walk-ins have no
account and are never told. A refused step (409) tells nobody.

**The wait changed (`queue_wait_changed`).** The same calls also tell the people further back (number 3 and
beyond; the first two get the turn message instead) when their wait moves. The params are
`{ shop_name, minutes, entry_id }`, in the app and by email (no SMS). The minutes last told are kept in the
params of the last `queue_wait_changed` of that entry, and a person not told yet counts as 0, so a customer
is told when their wait first reaches `WAIT_CHANGE_MINUTES` (10, in `routers/owner_queue.py`) and again each
time it moves by 10 minutes or more. No migration is needed. A walk-in joining at the end changes nobody's
wait, so adding a walk-in sends nothing.
