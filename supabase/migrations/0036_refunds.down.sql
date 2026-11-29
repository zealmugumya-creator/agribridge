-- AgriBridge migration 0036 — Refund workflow ROLLBACK
-- Run this in Supabase SQL Editor to undo migration 0036.

begin;

drop policy if exists refunds_buyer_read   on public.refunds;
drop policy if exists refunds_admin_read   on public.refunds;
drop policy if exists refunds_service      on public.refunds;

drop table if exists public.refunds;

commit;
