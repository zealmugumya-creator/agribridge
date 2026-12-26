import React, { createContext, useContext, useEffect, useState } from 'react';
import * as WebBrowser from 'expo-web-browser';
import type { Session } from '@supabase/supabase-js';
import { supabase } from './supabase';
import { REDIRECT } from './config';

type Ctx = {
  session: Session | null;
  loading: boolean;
  signIn: (email: string, password: string) => Promise<void>;
  signInGoogle: () => Promise<void>;
  signOut: () => Promise<void>;
  signUp: (d: SignUpData) => Promise<{ needsConfirm: boolean }>;
  role: string;
};
export type SignUpData = { name: string; email: string; phone: string; password: string; role: string; district: string; versions: Record<string, string> };
const AuthCtx = createContext<Ctx>(null as any);
export const useAuth = () => useContext(AuthCtx);

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const [session, setSession] = useState<Session | null>(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    supabase.auth.getSession().then(({ data }) => {
      setSession(data.session);
      setLoading(false);
    });
    const { data } = supabase.auth.onAuthStateChange((_e, s) => setSession(s));
    return () => data.subscription.unsubscribe();
  }, []);

  const signIn = async (email: string, password: string) => {
    const { error } = await supabase.auth.signInWithPassword({ email: email.trim(), password });
    if (error) throw new Error(error.message);
  };

  const signInGoogle = async () => {
    const { data, error } = await supabase.auth.signInWithOAuth({
      provider: 'google',
      options: { redirectTo: REDIRECT, skipBrowserRedirect: true, queryParams: { prompt: 'select_account' } },
    });
    if (error || !data?.url) throw new Error(error?.message || 'Could not start Google sign-in');
    const res = await WebBrowser.openAuthSessionAsync(data.url, REDIRECT);
    if (res.type !== 'success') return;
    const frag = res.url.split('#')[1] || '';
    const p = new URLSearchParams(frag);
    const at = p.get('access_token');
    const rt = p.get('refresh_token');
    if (!at || !rt) throw new Error('Google sign-in did not complete.');
    const { error: e2 } = await supabase.auth.setSession({ access_token: at, refresh_token: rt });
    if (e2) throw new Error(e2.message);
  };

  const signUp = async (d: SignUpData) => {
    const { data, error } = await supabase.auth.signUp({
      email: d.email.trim(),
      password: d.password,
      options: {
        data: {
          name: d.name, full_name: d.name, phone: d.phone, role: d.role, district: d.district,
          legal_signup: { accepted_at: new Date().toISOString(), versions: d.versions },
          marketing_optin: { sms: false },
        },
      },
    });
    if (error) throw new Error(error.message);
    return { needsConfirm: !data.session };
  };

  const role = String((session?.user.user_metadata as any)?.role || 'vendor');

  const signOut = async () => {
    await supabase.auth.signOut();
  };

  return <AuthCtx.Provider value={{ session, loading, signIn, signInGoogle, signOut, signUp, role }}>{children}</AuthCtx.Provider>;
}
