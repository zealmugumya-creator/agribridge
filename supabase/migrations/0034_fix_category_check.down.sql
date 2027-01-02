-- Rollback 0034: restore a permissive category check (drops the strict slug list).
begin;

alter table public.listings drop constraint if exists listings_category_check;

commit;
