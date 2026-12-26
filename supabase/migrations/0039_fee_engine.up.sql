-- 0039_fee_engine.up.sql
-- Copyright (C) 2026 zealmugumya-creator. All rights reserved.
--
-- Automated fee engine, phase 1 (ships DARK: nothing changes until an admin turns it on).
--
--   * fee_schedules      versioned fee rules; a schedule is immutable once it leaves draft
--   * fee_events         append-only log of who proposed / activated / changed what, and why
--   * fee_settings       one row: engine on/off, which gateway costs are assumed, SMS cost
--   * gateway_costs      what each payment channel charges us (editable, estimates at first)
--   * platform_costs     the fixed monthly bill (servers, SMS bundle, agent ...)
--   * fee_snapshots      what was quoted on each order; never rewritten
--   * ledger accounts    BUYER_FEE_HELD, BUYER_FEE_REVENUE, PROVIDER_FEE_EXPENSE
--   * create_payout_for_order() now uses the order's fee snapshot when one exists,
--     and falls back to platform_config.commission_pct exactly as before otherwise.
--
-- Apply after 0038. Additive; safe to re-run. Does not move money and posts no journals.
-- Rollback: 0039_fee_engine.down.sql
begin;

-- ── Fee schedules ────────────────────────────────────────────────────────────
create table if not exists public.fee_schedules (
  id              uuid primary key default gen_random_uuid(),
  version         integer generated always as identity,
  name            text not null,
  status          text not null default 'draft',
  params          jsonb not null,
  reason          text,
  created_by      text,
  created_at      timestamptz not null default now(),
  activated_by    text,
  activated_at    timestamptz,
  effective_from  timestamptz,
  superseded_at   timestamptz,
  constraint fee_schedules_status_chk check (status in ('draft','active','retired')),
  constraint fee_schedules_active_has_date_chk
    check (status = 'draft' or effective_from is not null)
);
create index if not exists idx_fee_schedules_effective on public.fee_schedules (effective_from desc)
  where status = 'active';

-- A schedule's rules cannot be edited once it is no longer a draft. To change fees,
-- propose a new schedule; the old one stays on record for the orders that used it.
create or replace function public.fee_schedules_guard()
returns trigger language plpgsql as $$
begin
  if tg_op = 'DELETE' then
    if old.status <> 'draft' then
      raise exception 'a fee schedule that has been activated cannot be deleted' using errcode = '22023';
    end if;
    return old;
  end if;
  if old.status <> 'draft' and (new.params is distinct from old.params or new.name is distinct from old.name) then
    raise exception 'the rules of an activated fee schedule are immutable; create a new schedule' using errcode = '22023';
  end if;
  return new;
end $$;
drop trigger if exists trg_fee_schedules_guard on public.fee_schedules;
create trigger trg_fee_schedules_guard before update or delete on public.fee_schedules
  for each row execute function public.fee_schedules_guard();

-- ── Append-only change log ───────────────────────────────────────────────────
create table if not exists public.fee_events (
  id          bigint generated always as identity primary key,
  at          timestamptz not null default now(),
  actor       text,
  action      text not null,          -- proposed | activated | engine_on | engine_off | cost_changed | ...
  schedule_id uuid references public.fee_schedules(id),
  reason      text,
  detail      jsonb not null default '{}'::jsonb
);
create or replace function public.fee_events_block_mutation()
returns trigger language plpgsql as $$
begin
  raise exception 'fee_events is append-only' using errcode = '22023';
end $$;
drop trigger if exists trg_fee_events_append_only on public.fee_events;
create trigger trg_fee_events_append_only before update or delete on public.fee_events
  for each row execute function public.fee_events_block_mutation();

-- ── Settings, gateway costs, fixed costs ─────────────────────────────────────
create table if not exists public.fee_settings (
  id                 integer primary key default 1 check (id = 1),
  engine_enabled     boolean not null default false,
  sms_per_order_ugx  numeric(12,2) not null default 105 check (sms_per_order_ugx >= 0),
  orders_per_payout  integer not null default 1 check (orders_per_payout between 1 and 200),
  updated_at         timestamptz not null default now(),
  updated_by         text
);
insert into public.fee_settings (id) values (1) on conflict (id) do nothing;

create table if not exists public.gateway_costs (
  channel            text primary key,   -- mtn_momo | airtel_momo | flutterwave | pesapal | card | cash | bank
  collect_pct        numeric(6,3) not null default 0 check (collect_pct between 0 and 20),
  collect_flat       numeric(12,2) not null default 0 check (collect_flat >= 0),
  payout_pct         numeric(6,3) not null default 0 check (payout_pct between 0 and 20),
  payout_flat        numeric(12,2) not null default 0 check (payout_flat >= 0),
  payout_flat_below  numeric(14,2) not null default 0 check (payout_flat_below >= 0),
  is_estimate        boolean not null default true,
  source_note        text,
  updated_at         timestamptz not null default now(),
  updated_by         text
);
insert into public.gateway_costs
  (channel, collect_pct, collect_flat, payout_pct, payout_flat, payout_flat_below, is_estimate, source_note) values
  ('mtn_momo',    1.5, 0, 1.2, 1000, 125000, true, 'ESTIMATE: replace with the rate in the MTN contract'),
  ('airtel_momo', 1.5, 0, 1.2, 1000, 125000, true, 'ESTIMATE: replace with the rate in the Airtel contract'),
  ('flutterwave', 3.0, 0, 1.2, 1000, 125000, true, 'Flutterwave Uganda public pricing as noted in the project plan; confirm on your account'),
  ('pesapal',     3.0, 0, 1.2, 1000, 125000, true, 'ESTIMATE: Pesapal publishes no rate; ask for a quote'),
  ('card',        3.0, 0, 1.2, 1000, 125000, true, 'ESTIMATE'),
  ('cash',        0,   0, 1.2, 1000, 125000, true, 'Cash on delivery has no collection fee; payouts still cost money'),
  ('bank',        0,   0, 1.2, 1000, 125000, true, 'Bank transfer in; payout cost is an estimate')
on conflict (channel) do nothing;

create table if not exists public.platform_costs (
  id          uuid primary key default gen_random_uuid(),
  name        text not null,
  category    text not null default 'other',     -- hosting | sms | people | marketing | support | other
  amount_ugx  numeric(14,2) not null check (amount_ugx >= 0),
  period      text not null default 'monthly',   -- monthly | annual | one_off
  is_estimate boolean not null default true,
  active      boolean not null default true,
  note        text,
  created_at  timestamptz not null default now(),
  created_by  text,
  constraint platform_costs_period_chk check (period in ('monthly','annual','one_off'))
);

-- ── What was quoted on each order ────────────────────────────────────────────
create table if not exists public.fee_snapshots (
  id                 uuid primary key default gen_random_uuid(),
  order_id           uuid not null unique,
  payment_ref        text not null,
  schedule_id        uuid not null references public.fee_schedules(id),
  order_amount       numeric(18,2) not null check (order_amount > 0),
  seller_commission  numeric(18,2) not null check (seller_commission >= 0),
  buyer_fee          numeric(18,2) not null check (buyer_fee >= 0),
  delivery_margin    numeric(18,2) not null default 0 check (delivery_margin >= 0),
  payment_method     text,
  detail             jsonb not null default '{}'::jsonb,
  created_at         timestamptz not null default now(),
  constraint fee_snapshots_seller_lt_order check (seller_commission <= order_amount)
);
create index if not exists idx_fee_snapshots_ref on public.fee_snapshots (payment_ref);

create or replace function public.fee_snapshots_block_mutation()
returns trigger language plpgsql as $$
begin
  raise exception 'fee_snapshots is append-only: the fee quoted on an order never changes' using errcode = '22023';
end $$;
drop trigger if exists trg_fee_snapshots_append_only on public.fee_snapshots;
create trigger trg_fee_snapshots_append_only before update or delete on public.fee_snapshots
  for each row execute function public.fee_snapshots_block_mutation();

-- ── Row level security: backend (service role) and admins only ───────────────
do $$
declare t text;
begin
  foreach t in array array['fee_schedules','fee_events','fee_settings','gateway_costs','platform_costs','fee_snapshots']
  loop
    execute format('alter table public.%I enable row level security', t);
    execute format('drop policy if exists %I on public.%I', t || '_service_0039', t);
    execute format('create policy %I on public.%I for all to service_role using (true) with check (true)',
                   t || '_service_0039', t);
  end loop;
end $$;

-- ── Ledger accounts ──────────────────────────────────────────────────────────
insert into public.ledger_accounts (code, name, account_type, normal_side) values
  ('BUYER_FEE_HELD',        'Buyer service fees collected, not yet earned (order not delivered)', 'liability', 'credit'),
  ('BUYER_FEE_REVENUE',     'AgriBridge buyer service fee revenue',                                 'revenue',   'credit'),
  ('PROVIDER_FEE_EXPENSE',  'Fees charged to us by payment providers',                              'expense',   'debit')
on conflict (code) do nothing;

-- ── Atomic activation of a schedule ──────────────────────────────────────────
create or replace function public.activate_fee_schedule(
  p_id uuid, p_actor text, p_reason text, p_effective_from timestamptz,
  p_kind text default 'same'
) returns uuid
language plpgsql security definer set search_path = public, pg_temp as $$
declare v_old uuid;
begin
  if p_reason is null or length(btrim(p_reason)) < 8 then
    raise exception 'a reason of at least 8 characters is required' using errcode = '22023';
  end if;
  perform 1 from public.fee_schedules where id = p_id and status = 'draft' for update;
  if not found then
    raise exception 'only a draft schedule can be activated' using errcode = '22023';
  end if;
  select id into v_old from public.fee_schedules
    where status = 'active' and effective_from <= p_effective_from and superseded_at is null
    order by effective_from desc limit 1 for update;
  if v_old is not null then
    update public.fee_schedules set superseded_at = p_effective_from, status = 'retired' where id = v_old;
  end if;
  update public.fee_schedules
     set status = 'active', activated_by = p_actor, activated_at = now(), effective_from = p_effective_from
   where id = p_id;
  insert into public.fee_events (actor, action, schedule_id, reason, detail)
  values (p_actor, 'activated', p_id, p_reason,
          jsonb_build_object('effective_from', p_effective_from, 'replaces', v_old, 'kind', p_kind));
  return p_id;
end $$;
revoke all on function public.activate_fee_schedule(uuid, text, text, timestamptz, text) from public;
grant execute on function public.activate_fee_schedule(uuid, text, text, timestamptz, text) to service_role;

-- ── Payout creation: use the quoted fee when the order has a snapshot ────────
create or replace function public.create_payout_for_order()
returns trigger
language plpgsql
security definer
set search_path = public, pg_temp
as $$
declare
  v_gross      numeric(18,2);
  v_pct        numeric(6,2);
  v_commission numeric(18,2);
  v_snap       numeric(18,2);
begin
  if new.farmer_id is null
     or coalesce(new.status, '') <> 'delivered'
     or coalesce(new.payment_status, '') <> 'paid' then
    return new;
  end if;

  v_gross := round(coalesce(nullif(new.total_amount, 0), new.total_price, 0)::numeric, 2);
  if v_gross <= 0 then
    return new;
  end if;

  select seller_commission into v_snap from public.fee_snapshots where order_id = new.id;
  if found then
    -- The commission quoted when the order was placed, whatever the schedule says today.
    v_commission := least(greatest(v_snap, 0), v_gross);
    v_pct := round(v_commission * 100.0 / v_gross, 2);
  else
    select coalesce(commission_pct, 0) into v_pct from public.platform_config where id = 1;
    v_pct := least(greatest(coalesce(v_pct, 0), 0), 100);
    v_commission := round(v_gross * v_pct / 100.0, 2);
  end if;

  insert into public.payouts (
    order_id, farmer_id, gross_amount, commission_pct,
    commission_amount, net_amount, status
  ) values (
    new.id, new.farmer_id, v_gross, v_pct,
    v_commission, v_gross - v_commission, 'pending'
  )
  on conflict (order_id) do nothing;

  return new;
end $$;
revoke all on function public.create_payout_for_order() from public;

commit;
