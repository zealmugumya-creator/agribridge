-- 0040: reserves, transporter payouts and the payout lifecycle. ADDITIVE ONLY.
-- Requires 0013 (ledger) and 0039 (fee engine). Not applied to any database yet.
-- Does not touch orders, payments, payouts, refunds or any existing column.

-- Restricted reserves are liabilities (money we hold, never profit).
begin;

insert into public.ledger_accounts (code, name, account_type, normal_side) values
  ('REFUND_RESERVE',         'Refund reserve (restricted, not profit)',   'liability', 'credit'),
  ('DISPUTE_RESERVE',        'Dispute reserve (restricted, not profit)',  'liability', 'credit'),
  ('LOGISTICS_RESERVE',      'Logistics reserve (restricted, not profit)','liability', 'credit'),
  ('REFUND_LOSS_EXPENSE',    'Refunds not covered by the reserve',        'expense',   'debit'),
  ('RESERVE_RELEASE_INCOME', 'Reserve released to income',                'revenue',   'credit')
on conflict (code) do nothing;

-- What AgriBridge owes a transporter for one delivery. (Farmers already have `payouts`.)
create table if not exists public.transporter_payouts (
  id              uuid primary key default gen_random_uuid(),
  delivery_id     uuid not null unique,                 -- one obligation per delivery
  order_id        uuid not null,
  transporter_id  uuid not null,
  gross_amount    numeric(14,2) not null check (gross_amount > 0),
  levy_amount     numeric(14,2) not null check (levy_amount >= 0 and levy_amount <= gross_amount),
  net_amount      numeric(14,2) generated always as (gross_amount - levy_amount) stored,
  levy_pct        numeric(6,3) not null default 0,
  status          text not null default 'pending' check (status in ('pending','paid','cancelled')),
  created_at      timestamptz not null default now(),
  paid_at         timestamptz
);
create index if not exists transporter_payouts_status_idx on public.transporter_payouts (status, transporter_id);

-- One row per attempt to pay one obligation (farmer payout or transporter payout).
create table if not exists public.payout_attempts (
  id            uuid primary key default gen_random_uuid(),
  payee_type    text not null check (payee_type in ('farmer','transporter')),
  source_id     text not null,                          -- payouts.id or transporter_payouts.id
  payee_id      text not null,
  batch_key     text not null,                          -- one provider transfer can cover many sources
  amount        numeric(14,2) not null check (amount > 0),
  status        text not null default 'pending' check (status in ('pending','processing','successful','failed')),
  approved_by   uuid,
  approved_at   timestamptz,
  provider      text,
  provider_ref  text,
  provider_fee  numeric(14,2),
  error         text,
  created_at    timestamptz not null default now(),
  updated_at    timestamptz not null default now(),
  unique (batch_key, source_id)
);
-- THE duplicate-payout guard: at most one live attempt per obligation. Failed attempts do not count.
create unique index if not exists payout_attempts_one_live
  on public.payout_attempts (payee_type, source_id) where status in ('pending','processing','successful');

-- Only legal status moves; nothing is ever deleted; a successful attempt is frozen.
create or replace function public.payout_attempts_guard() returns trigger language plpgsql as $$
begin
  if tg_op = 'DELETE' then raise exception 'payout attempts cannot be deleted' using errcode = '23514'; end if;
  if old.status = 'successful' then raise exception 'a successful payout cannot be changed' using errcode = '23514'; end if;
  if new.status <> old.status and not (
       (old.status = 'pending'    and new.status = 'processing') or
       (old.status = 'processing' and new.status in ('successful','failed')) or
       (old.status = 'failed'     and new.status = 'pending')) then
    raise exception 'illegal payout status change % -> %', old.status, new.status using errcode = '23514';
  end if;
  if new.amount <> old.amount or new.source_id <> old.source_id or new.payee_id <> old.payee_id then
    raise exception 'payout attempt amount and payee cannot change' using errcode = '23514';
  end if;
  new.updated_at := now();
  return new;
end $$;
drop trigger if exists payout_attempts_guard_t on public.payout_attempts;
create trigger payout_attempts_guard_t before update or delete on public.payout_attempts
  for each row execute function public.payout_attempts_guard();

alter table public.transporter_payouts enable row level security;
alter table public.payout_attempts enable row level security;
revoke all on public.transporter_payouts, public.payout_attempts from anon, authenticated;
grant select, insert, update on public.transporter_payouts, public.payout_attempts to service_role;

commit;
