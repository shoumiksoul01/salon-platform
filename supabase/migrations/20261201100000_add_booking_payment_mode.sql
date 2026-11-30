-- FR-03.3: remember which payment mode the customer chose (deposit, full or pay at shop).
-- Before this a pending online booking could not tell a deposit from a full payment.
alter table public.bookings
  add column if not exists payment_mode text not null default 'pay_at_shop'
  check (payment_mode in ('deposit', 'full', 'pay_at_shop'));
