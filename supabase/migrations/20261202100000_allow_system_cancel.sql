-- FR-05.3: a booking whose customer never confirmed is released by the platform itself,
-- so `cancelled_by` may also be 'system' (besides 'customer' and 'shop').
alter table public.bookings drop constraint if exists bookings_cancelled_by_check;
alter table public.bookings
  add constraint bookings_cancelled_by_check
  check (cancelled_by in ('customer', 'shop', 'system'));
