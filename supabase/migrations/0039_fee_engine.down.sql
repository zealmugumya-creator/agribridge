-- 0039_fee_engine.down.sql: restores the 0016 payout trigger and drops the fee tables.
-- Refuses to run if any fee snapshot or ledger journal references the new accounts,
-- because dropping them would erase accounting history.
begin;

do $$
begin
  if exists (select 1 from public.fee_snapshots limit 1) then
    raise exception 'fee_snapshots has rows; archive them before rolling back';
  end if;
  if exists (select 1 from public.ledger_lines where account_code in
             ('BUYER_FEE_HELD','BUYER_FEE_REVENUE','PROVIDER_FEE_EXPENSE') limit 1) then
    raise exception 'ledger lines use the fee accounts; rolling back would erase history';
  end if;
end $$;

create or replace function public.create_payout_for_order()
returns trigger language plpgsql security definer set search_path = public, pg_temp as $$
declare v_gross numeric(18,2); v_pct numeric(6,2); v_commission numeric(18,2);
begin
  if new.farmer_id is null or coalesce(new.status, '') <> 'delivered'
     or coalesce(new.payment_status, '') <> 'paid' then return new; end if;
  v_gross := round(coalesce(nullif(new.total_amount, 0), new.total_price, 0)::numeric, 2);
  if v_gross <= 0 then return new; end if;
  select coalesce(commission_pct, 0) into v_pct from public.platform_config where id = 1;
  v_pct := least(greatest(coalesce(v_pct, 0), 0), 100);
  v_commission := round(v_gross * v_pct / 100.0, 2);
  insert into public.payouts (order_id, farmer_id, gross_amount, commission_pct, commission_amount, net_amount, status)
  values (new.id, new.farmer_id, v_gross, v_pct, v_commission, v_gross - v_commission, 'pending')
  on conflict (order_id) do nothing;
  return new;
end $$;
revoke all on function public.create_payout_for_order() from public;

drop function if exists public.activate_fee_schedule(uuid, text, text, timestamptz, text);
drop table if exists public.fee_snapshots;
drop table if exists public.platform_costs;
drop table if exists public.gateway_costs;
drop table if exists public.fee_settings;
drop table if exists public.fee_events;
drop table if exists public.fee_schedules;
delete from public.ledger_accounts where code in ('BUYER_FEE_HELD','BUYER_FEE_REVENUE','PROVIDER_FEE_EXPENSE');
drop function if exists public.fee_snapshots_block_mutation();
drop function if exists public.fee_events_block_mutation();
drop function if exists public.fee_schedules_guard();
commit;
