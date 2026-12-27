-- Run ONLY after the site using my_farmer_profile() is live.
revoke select (phone) on public.farmers from authenticated;
