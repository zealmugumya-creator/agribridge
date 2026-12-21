-- Reverts 0038. Fails if rows with provider mtn_momo/airtel_momo exist; re-label them first.
alter table public.payment_transactions drop constraint if exists payment_transactions_provider_check;
alter table public.payment_transactions add constraint payment_transactions_provider_check
  check (provider in ('pesapal','flutterwave','africas_talking','manual','cash','bank'));
