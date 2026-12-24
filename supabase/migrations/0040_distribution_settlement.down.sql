-- Reverses 0040. Refuses if any money has been recorded through the new objects.
begin;

do $$
begin
  if exists (select 1 from public.payout_attempts) or exists (select 1 from public.transporter_payouts) then
    raise exception 'payout data exists; keep it or export it first';
  end if;
  if exists (select 1 from public.ledger_lines where account_code in
       ('REFUND_RESERVE','DISPUTE_RESERVE','LOGISTICS_RESERVE','REFUND_LOSS_EXPENSE','RESERVE_RELEASE_INCOME')) then
    raise exception 'ledger lines reference the reserve accounts; they are immutable, so keep them';
  end if;
end $$;
drop trigger if exists payout_attempts_guard_t on public.payout_attempts;
drop function if exists public.payout_attempts_guard();
drop table if exists public.payout_attempts;
drop table if exists public.transporter_payouts;
delete from public.ledger_accounts where code in
  ('REFUND_RESERVE','DISPUTE_RESERVE','LOGISTICS_RESERVE','REFUND_LOSS_EXPENSE','RESERVE_RELEASE_INCOME');

commit;
