import { API, WEBSITE } from './config';
import { supabase } from './supabase';

export type Listing = {
  id: string;
  crop_name: string;
  price_per_kg: number;
  quantity_kg?: number;
  unit?: string;
  sale_unit?: string;
  district?: string;
  image_url?: string;
  farmer_id?: string;
  farmer_name?: string;
  farmers?: { full_name?: string } | null;
};

export type Order = {
  id: string;
  order_ref?: string;
  product?: string;
  quantity?: number;
  status?: string;
  payment_status?: string;
  total_price?: number;
  total_amount?: number;
  tracking_code?: string;
  created_at?: string;
};

async function token(): Promise<string | null> {
  const { data } = await supabase.auth.getSession();
  return data.session?.access_token ?? null;
}

async function call<T>(path: string, init: RequestInit = {}, auth = false): Promise<T> {
  const headers: Record<string, string> = { 'Content-Type': 'application/json', ...(init.headers as any) };
  if (auth) {
    const t = await token();
    if (!t) throw new Error('Please sign in again.');
    headers.Authorization = 'Bearer ' + t;
  }
  const r = await fetch(API + path, { ...init, headers });
  const j: any = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(j.error || 'Request failed (' + r.status + ')');
  return j as T;
}

export const getListings = (crop = '') =>
  call<Listing[]>('/api/listings' + (crop ? '?crop=' + encodeURIComponent(crop) : ''));

export const getMyOrders = () => call<Order[]>('/api/buyer/orders', {}, true);

export const getProviders = () =>
  call<{ providers: Record<string, boolean>; bank_accounts?: any }>('/api/pay/providers');

export type CartLine = { id: string; name: string; price: number; qty: number; unit: string; farmerId?: string };

export const createOrder = (items: CartLine[], address: string, method: string) =>
  call<{ order_ref: string; tracking_code?: string; order_id?: string }>(
    '/api/orders',
    {
      method: 'POST',
      headers: { 'Idempotency-Key': Math.random().toString(36).slice(2) + Date.now().toString(36) },
      body: JSON.stringify({
        items: items.map((i) => ({
          listing_id: i.id,
          farmer_id: i.farmerId ?? null,
          product: i.name,
          quantity: i.qty,
          unit: i.unit,
          price_per_unit: i.price,
          currency: 'UGX',
          item_category: 'produce',
        })),
        delivery_address: address,
        payment_method: method,
      }),
    },
    true,
  );

export const startMomo = (provider: string, orderRef: string, amount: number, phone: string, email: string) =>
  call<{ ok: boolean; message?: string; link?: string; error?: string; fallback?: string }>(
    '/api/pay/initiate',
    { method: 'POST', body: JSON.stringify({ provider, order_ref: orderRef, amount: Math.round(amount), phone, email }) },
    true,
  );

export const payStatus = (orderRef: string) =>
  call<{ ok: boolean; status?: string }>('/api/pay/status?order_ref=' + encodeURIComponent(orderRef), {}, true);

// ---------- sign-up legal consent (same manifest the website uses) ----------

export type LegalDoc = { doc_type: string; version: string; title: string; versioned_url: string; applies_to_roles: string[] };

export async function legalForRole(role: string): Promise<{ versions: Record<string, string>; docs: LegalDoc[] }> {
  const r = await fetch(WEBSITE + '/legal/manifest.json', { headers: { 'Cache-Control': 'no-cache' } });
  if (!r.ok) throw new Error('Could not load the latest terms. Check your connection.');
  const m: any = await r.json();
  const key = role === 'restaurant' || role === 'b2b' ? 'hotel' : role;
  const docs: LegalDoc[] = ((m.role_documents[key] || []) as string[]).map((k) => m.documents[k]).filter(Boolean);
  const versions: Record<string, string> = {};
  docs.forEach((d) => (versions[d.doc_type] = d.version));
  return { versions, docs };
}

// ---------- farmer side ----------
export type NewListing = { crop_name: string; quantity_kg: number; price_per_kg: number; district: string; description: string };

export const createListing = (l: NewListing) =>
  call<{ ok: boolean }>('/api/listings', { method: 'POST', body: JSON.stringify({ ...l, sale_unit: 'per kg' }) }, true);

export const setOrderStatus = (orderId: string, status: 'confirmed' | 'in_transit' | 'delivered' | 'cancelled') =>
  call<{ ok?: boolean }>('/api/orders/' + encodeURIComponent(orderId) + '/status', { method: 'POST', body: JSON.stringify({ status }) }, true);

export async function myListings(): Promise<Listing[]> {
  const { data: u } = await supabase.auth.getUser();
  if (!u.user) throw new Error('Please sign in again.');
  const { data, error } = await supabase.from('listings').select('*').eq('farmer_id', u.user.id).order('created_at', { ascending: false }).limit(200);
  if (error) throw new Error(error.message);
  return (data || []) as Listing[];
}

export async function farmerOrders(): Promise<any[]> {
  const { data: u } = await supabase.auth.getUser();
  if (!u.user) throw new Error('Please sign in again.');
  const { data, error } = await supabase.from('orders').select('*').eq('farmer_id', u.user.id).order('created_at', { ascending: false }).limit(200);
  if (error) throw new Error(error.message);
  return data || [];
}

export async function removeListing(id: string) {
  const { error } = await supabase.from('listings').update({ is_available: false }).eq('id', id);
  if (error) throw new Error(error.message);
}
