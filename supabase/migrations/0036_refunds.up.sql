-- AgriBridge migration 0036 — Refund workflow
-- Copyright (C) 2026 zealmugumya-creator. All rights reserved.
--
-- Phase 10 of the payment-system upgrade spec.
--
-- PURPOSE
-- ───────
-- Introduces a `refunds` table that tracks every customer-refund request and
-- its resolution lifecycle.  A refund row is created by an admin action and
-- progresses: requested → approved → processing → completed | rejected.
--
-- A completed refund:
--   • sets orders.payment_status to 'refunded'
--   • writes an event to payment_events ('refunded')
--   • posts a reversing ledger journal (debit CUSTOMER_REFUND_PAYABLE, credit
--     PROVIDER_CLEARING) so the double-entry stays balanced
--
-- SAFETY
-- ──────
-- * Additive only — no existing tables are modified.
-- * All objects use IF NOT EXISTS guards — safe to re-run.
-- * Rollback: 0036_refunds.down.sql
--
-- APPLY
-- ─────
-- Do NOT apply automatically. Wait for explicit user approval.
-- Then: Supabase SQL Editor → paste this file → Run.

begin;

-- ── refunds ──────────────────────────────────────────────────────────────────
-- One row per refund request.  A single order may have multiple partial refund
-- rows (e.g. one item returned), but the total refunded amount must never
-- exceed the order's total_price (enforced by the backend, not a DB constraint,
-- because partial refunds need to be summed across rows).
--
-- Columns:
--   id                — internal PK
--   order_ref         — links to orders.payment_ref
--   transaction_id    — FK to payment_transactions (the original payment row)
--   requested_by      — auth.uid() of the admin who raised the request
--   approved_by       — auth.uid() of the admin who approved it (null until approved)
--   amount            — refund amount in UGX
--   currency          — always 'UGX' for now
--   reason            — why the refund is being issued
--   provider          — which provider will process the reversal
--   provider_ref      — provider's own refund reference (set when processing/completed)
--   status            — requested → approved → processing → completed | rejected
--   rejection_reason  — set when status = rejected
--   ledger_journal_id — FK to ledger_journals once the reversing entry is posted
--   requested_at      — when the refund was raised
--   completed_at      — when status became completed
--   metadata          — provider-specific raw payload

create table if not exists public.refunds (
  id                uuid        primary key default gen_random_uuid(),
  order_ref         text        not null,
  transaction_id    uuid        references public.payment_transactions(id) on delete set null,
  requested_by      uuid        references auth.users(id) on delete set null,
  approved_by       uuid        references auth.users(id) on delete set null,
  amount            numeric(18,2) not null,
  currency          text        not null default 'UGX',
  reason            text        not null,
  provider          text,
  provider_ref      text,
  status            text        not null default 'requested',
  rejection_reason  text,
  ledger_journal_id uuid        references public.ledger_journals(id) on delete set null,
  requested_at      timestamptz not null default now(),
  completed_at      timestamptz,
  metadata          jsonb       not null default '{}'::jsonb,

  constraint refunds_amount_positive  check (amount > 0),
  constraint refunds_status_check     check (status in (
    'requested','approved','processing','completed','rejected'
  )),
  constraint refunds_provider_check   check (
    provider is null or
    provider in ('pesapal','flutterwave','africas_talking','manual','cash','bank')
  )
);

-- Fast lookup by order_ref (most admin queries start here)
create index if not exists idx_refunds_order_ref
  on public.refunds (order_ref, requested_at desc);

-- Fast lookup by status (admin queue views)
create index if not exists idx_refunds_status
  on public.refunds (status, requested_at desc);

-- Fast lookup by transaction (links back to the original payment)
create index if not exists idx_refunds_transaction
  on public.refunds (transaction_id);

-- ── RLS ──────────────────────────────────────────────────────────────────────
-- service_role: full access (backend writes)
-- authenticated admin: read all, insert/update (via service_role in practice)
-- buyer: read their own refunds
-- anon: no access

alter table public.refunds enable row level security;

drop policy if exists refunds_service on public.refunds;
create policy refunds_service on public.refunds
  for all to service_role using (true) with check (true);

drop policy if exists refunds_admin_read on public.refunds;
create policy refunds_admin_read on public.refunds
  for select to authenticated
  using (public.is_admin(auth.uid()));

drop policy if exists refunds_buyer_read on public.refunds;
create policy refunds_buyer_read on public.refunds
  for select to authenticated
  using (
    exists (
      select 1 from public.orders o
      where o.payment_ref = refunds.order_ref
        and o.buyer_id    = auth.uid()
      limit 1
    )
  );

revoke all on public.refunds from anon;
grant select          on public.refunds to authenticated;
grant all             on public.refunds to service_role;

commit;
