-- Farmers' phone numbers: readable only by the owner.
-- Order matters: create the function, deploy the site that uses it, THEN revoke.
begin;

create or replace function public.my_farmer_profile()
returns table (full_name text, phone text, district text, sub_county text, village text,
               farm_size_acres numeric, crops_grown text[], is_verified boolean,
               is_premium boolean, profile_photo text, created_at timestamptz)
language sql stable security definer set search_path = public as $$
  select f.full_name, f.phone, f.district, f.sub_county, f.village, f.farm_size_acres,
         f.crops_grown, f.is_verified, f.is_premium, f.profile_photo, f.created_at
  from public.farmers f where f.id = auth.uid() limit 1;
$$;
revoke all on function public.my_farmer_profile() from public, anon;
grant execute on function public.my_farmer_profile() to authenticated;

commit;
