-- Allow direct MTN MoMo / Airtel Money as recorded payment providers.
-- NOT applied automatically: review, then run in the LIVE Supabase project (lvloaweijidgcuezdnmu).
begin;

alter table public.payment_transactions drop constraint if exists payment_transactions_provider_check;
alter table public.payment_transactions add constraint payment_transactions_provider_check
  check (provider in ('pesapal','flutterwave','africas_talking','manual','cash','bank','mtn_momo','airtel_momo'));

commit;
