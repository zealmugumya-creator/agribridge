import { API } from './config';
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
