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
  category?: string;
  is_organic?: boolean;
  is_verified?: boolean;
  farmers?: { full_name?: string; is_verified?: boolean } | null;
};

export type Order = {
  id: string;
  order_ref?: string;
  payment_ref?: string;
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

const SLOW = 'The server is taking too long (it may be waking up). Please try again in a moment.';
const OFFLINE = 'No connection. Check your internet and try again.';

// Fire-and-forget: the free host sleeps when idle, so wake it before the buyer needs it.
export const warmUp = () => { fetch(API + '/health', { method: 'GET' }).catch(() => {}); };

async function call<T>(path: string, init: RequestInit = {}, auth = false, timeoutMs = 30000): Promise<T> {
  const headers: Record<string, string> = { 'Content-Type': 'application/json', ...(init.headers as any) };
  if (auth) {
    const t = await token();
    if (!t) throw new Error('Please sign in again.');
    headers.Authorization = 'Bearer ' + t;
  }
  const ctl = new AbortController();
  const timer = setTimeout(() => ctl.abort(), timeoutMs);
  let r: Response;
  try {
    r = await fetch(API + path, { ...init, headers, signal: ctl.signal });
  } catch (e: any) {
    throw new Error(e?.name === 'AbortError' ? SLOW : OFFLINE);
  } finally {
    clearTimeout(timer);
  }
  const j: any = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(j.error || 'Request failed (' + r.status + ')');
  return j as T;
}

export const getListings = (crop = '') =>
  call<Listing[]>('/api/listings' + (crop ? '?crop=' + encodeURIComponent(crop) : ''));

export const getMyOrders = () => call<Order[]>('/api/buyer/orders', {}, true);

export const getProviders = () =>
  call<{ providers: Record<string, boolean>; bank_accounts?: any }>('/api/pay/providers');

export type CartLine = { id: string; name: string; price: number; qty: number; unit: string; farmerId?: string; category?: 'produce' | 'animal' | 'supply' };

export const createOrder = (items: CartLine[], address: string, method: string, idemKey?: string) =>
  call<{ order_ref: string; tracking_code?: string; order_id?: string }>(
    '/api/orders',
    {
      method: 'POST',
      headers: { 'Idempotency-Key': idemKey || Math.random().toString(36).slice(2) + Date.now().toString(36) },
      body: JSON.stringify({
        items: items.map((i) => ({
          listing_id: i.id,
          farmer_id: i.farmerId ?? null,
          product: i.name,
          quantity: i.qty,
          unit: i.unit,
          price_per_unit: i.price,
          currency: 'UGX',
          item_category: i.category || 'produce',
        })),
        delivery_address: address,
        payment_method: method,
      }),
    },
    true,
    60000,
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
export type NewListing = { crop_name: string; quantity_kg: number; price_per_kg: number; district: string; description: string; image_url?: string };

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

// ---------- photos ----------
export async function uploadPhoto(uri: string, kind: 'listings' | 'supplies' | 'avatars' = 'listings'): Promise<string> {
  const t = await token();
  if (!t) throw new Error('Please sign in again.');
  const ext = (uri.split('.').pop() || 'jpg').toLowerCase();
  const type = ext === 'png' ? 'image/png' : ext === 'webp' ? 'image/webp' : 'image/jpeg';
  const fd = new FormData();
  fd.append('kind', kind);
  fd.append('file', { uri, name: 'photo.' + ext, type } as any);
  const r = await fetch(API + '/api/uploads', { method: 'POST', headers: { Authorization: 'Bearer ' + t }, body: fd });
  const j: any = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(j.error || 'Upload failed');
  return j.url as string;
}

// ---------- tracking, receipts, notifications ----------
export const track = (code: string) => call<any>('/api/track/' + encodeURIComponent(code.replace(/\s+/g, '')));
export const receipt = (orderId: string) => call<any>('/api/buyer/orders/' + encodeURIComponent(orderId) + '/receipt', {}, true);
export const notifications = () => call<{ notifications: any[]; unread: number }>('/api/user/notifications', {}, true);
export const markAllRead = () => call<any>('/api/user/notifications/read-all', { method: 'POST' }, true);

// ---------- transporter ----------
export const tpMe = () => call<any>('/api/transporter/me', {}, true);
export const tpJobs = () => call<{ jobs: any[] }>('/api/transporter/jobs', {}, true);
export const tpClaim = (id: string) => call<any>('/api/transporter/jobs/' + id + '/claim', { method: 'POST', body: '{}' }, true);
export const tpDeliveries = () => call<{ deliveries: any[] }>('/api/transporter/deliveries', {}, true);
export const tpAdvance = (id: string, status: string) =>
  call<any>('/api/transporter/deliveries/' + id + '/status', { method: 'POST', body: JSON.stringify({ status }) }, true);
export const tpAvailability = (is_available: boolean) =>
  call<any>('/api/transporter/availability', { method: 'POST', body: JSON.stringify({ is_available }) }, true);
export const tpLocation = (lat: number, lng: number) =>
  call<any>('/api/transporter/location', { method: 'POST', body: JSON.stringify({ lat, lng }) }, true);
export async function tpProof(id: string, code: string, photoUri: string) {
  const t = await token();
  if (!t) throw new Error('Please sign in again.');
  const fd = new FormData();
  fd.append('code', code);
  fd.append('photo', { uri: photoUri, name: 'proof.jpg', type: 'image/jpeg' } as any);
  const r = await fetch(API + '/api/transporter/deliveries/' + id + '/proof', { method: 'POST', headers: { Authorization: 'Bearer ' + t }, body: fd });
  const j: any = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(j.error || 'Could not submit proof');
  return j;
}

// ---------- supplier ----------
export type Product = { id: string; name: string; category?: string; brand?: string; price: number; unit?: string; stock_qty?: number; in_stock?: boolean; image_url?: string };
export async function myProducts(): Promise<Product[]> {
  const { data: u } = await supabase.auth.getUser();
  if (!u.user) throw new Error('Please sign in again.');
  const { data, error } = await supabase.from('supplier_products').select('*').eq('supplier_id', u.user.id).order('created_at', { ascending: false }).limit(200);
  if (error) throw new Error(error.message);
  return (data || []) as Product[];
}
export async function addProduct(p: { name: string; category: string; brand: string; price: number; unit: string; stock_qty: number; description: string; image_url?: string }) {
  const { data: u } = await supabase.auth.getUser();
  if (!u.user) throw new Error('Please sign in again.');
  const { error } = await supabase.from('supplier_products').insert({ ...p, supplier_id: u.user.id, in_stock: p.stock_qty > 0 });
  if (error) throw new Error(error.message);
}
export async function deleteProduct(id: string) {
  const { error } = await supabase.from('supplier_products').delete().eq('id', id);
  if (error) throw new Error(error.message);
}

// ---------- edits and earnings ----------
export const updateListing = (id: string, patch: { crop_name?: string; price_per_kg?: number; quantity_kg?: number; description?: string; is_available?: boolean }) =>
  call<any>('/api/listings/' + encodeURIComponent(id), { method: 'PATCH', body: JSON.stringify(patch) }, true);

export async function updateProduct(id: string, patch: { name?: string; price?: number; stock_qty?: number; description?: string }) {
  const { error } = await supabase.from('supplier_products').update({ ...patch, ...(patch.stock_qty != null ? { in_stock: patch.stock_qty > 0 } : {}) }).eq('id', id);
  if (error) throw new Error(error.message);
}

export const tpEarnings = () => call<any>('/api/transporter/earnings', {}, true);

export const feeQuote = (items: { farmer_id?: string | null; amount: number }[], payment_method: string) =>
  call<{ enabled: boolean; buyer_fee?: number; buyer_total?: number }>(
    '/api/fees/quote', { method: 'POST', body: JSON.stringify({ items, payment_method }) }, true);

export type LiveRow = { crop: string; avg: number | null; ref_price: number | null; low: number | null; high: number | null; sellers: number; change_pct: number | null };
export const getLiveBoard = () => call<{ ok: boolean; rows: LiveRow[] }>('/api/market/live');

export type Animal = {
  id: string; farmer_id?: string; farmer_name?: string; name: string; species?: string; category?: string;
  price: number; unit?: string; qty?: number; district?: string; description?: string;
  health_cert?: boolean; maaif_certified?: boolean; image_url?: string; video_url?: string;
};
export async function getAnimals(): Promise<Animal[]> {
  const { data, error } = await supabase.from('animal_listings')
    .select('id,farmer_id,farmer_name,name,species,category,price,unit,qty,district,description,health_cert,maaif_certified,status,image_url,video_url,created_at')
    .eq('status', 'active').order('created_at', { ascending: false });
  if (error) throw new Error(error.message);
  return (data || []) as Animal[];
}
export const animalEmoji = (n = '') => {
  n = n.toLowerCase();
  if (/cow|cattle|friesian|ankole|bull/.test(n)) return '🐄';
  if (n.includes('goat')) return '🐐';
  if (/chicken|broiler|layer|kienyeji|chick/.test(n)) return '🐔';
  if (/pig|swine|pork/.test(n)) return '🐖';
  if (/tilapia|fish|catfish/.test(n)) return '🐟';
  if (n.includes('rabbit')) return '🐇';
  if (/bee|honey/.test(n)) return '🐝';
  return '🐾';
};

export async function myPayouts(): Promise<any[]> {
  const { data: u } = await supabase.auth.getUser();
  if (!u.user) throw new Error('Please sign in again.');
  const { data, error } = await supabase.from('payouts').select('*').eq('farmer_id', u.user.id).order('created_at', { ascending: false }).limit(200);
  if (error) throw new Error(error.message);
  return data || [];
}
