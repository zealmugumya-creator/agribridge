import { API } from './config';
import { supabase } from './supabase';

// Same endpoints and field names the website uses (static/index.html).

async function post(path: string, body: any, auth = false): Promise<{ status: number; json: any }> {
  const headers: Record<string, string> = { 'Content-Type': 'application/json' };
  if (auth) {
    const { data } = await supabase.auth.getSession();
    const t = data.session?.access_token;
    if (!t) return { status: 401, json: { error: 'Please log in first to send this request' } };
    headers.Authorization = 'Bearer ' + t;
  } else {
    const { data } = await supabase.auth.getSession();
    if (data.session?.access_token) headers.Authorization = 'Bearer ' + data.session.access_token;
  }
  try {
    const r = await fetch(API + path, { method: 'POST', headers, body: JSON.stringify(body) });
    const json: any = await r.json().catch(() => ({}));
    return { status: r.status, json };
  } catch {
    return { status: 0, json: {} };
  }
}

export type Result = { ok: boolean; message: string; ref?: string };

export const CONTACT_FALLBACK = 'We could not send that. Please try again, or WhatsApp us on +256 755 966 690.';

/** Website sendContactMsgCore: POST /api/contact, fallback insert into contact_messages. */
export async function sendContact(p: { full_name: string; contact: string; role: string; message: string }): Promise<Result> {
  const { status, json } = await post('/api/contact', p);
  let sent = status === 200 && json && json.ok;
  if (!sent && (status === 0 || status >= 500 || status === 404 || status === 405)) {
    try {
      const { error } = await supabase.from('contact_messages').insert(p);
      sent = !error;
    } catch { sent = false; }
  }
  if (sent) return { ok: true, message: "Message sent! We'll reply within 24 hours ✅" };
  if (json && json.error) return { ok: false, message: json.error };
  return { ok: false, message: CONTACT_FALLBACK };
}

export type ServiceKind = 'cold_storage' | 'refrigerated_transport' | 'loan';

/** Website submitServiceRequest: POST /api/service-requests (login required). */
export async function sendServiceRequest(p: {
  kind: ServiceKind; provider_name?: string; requester_name: string; requester_phone: string;
  amount_ugx: number | null; details: Record<string, any>;
}): Promise<Result> {
  const { status, json } = await post('/api/service-requests', p, true);
  if (status === 200 && json && json.ok) return { ok: true, message: '', ref: json.ref };
  if (status === 0) return { ok: false, message: 'No connection. Please check your internet and try again.' };
  return { ok: false, message: (json && json.error) || 'Could not send your request. Please try again.' };
}

/** Website callUssdApi: POST /api/ussd, response starts with CON or END. */
export async function ussdCall(sessionId: string, text: string): Promise<string | null> {
  try {
    const r = await fetch(API + '/api/ussd', {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ sessionId, phoneNumber: '+256700000000', networkCode: '200', serviceCode: '*789#', text }),
    });
    return await r.text();
  } catch { return null; }
}

export async function sessionInfo(): Promise<{ name: string; phone: string; email: string; signedIn: boolean }> {
  const { data } = await supabase.auth.getSession();
  const u: any = data.session?.user;
  const m = (u && u.user_metadata) || {};
  return {
    signedIn: !!u,
    name: m.name || m.full_name || (u?.email ? String(u.email).split('@')[0] : ''),
    phone: m.phone || '',
    email: u?.email || '',
  };
}
