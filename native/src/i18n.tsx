import React, { createContext, useContext, useEffect, useState } from 'react';
import AsyncStorage from '@react-native-async-storage/async-storage';

export type Lang = 'en' | 'sw' | 'lg';
export const LANGS: [Lang, string][] = [['en', 'English'], ['sw', 'Kiswahili'], ['lg', 'Luganda']];

// Luganda strings need review by a native speaker before launch.
const D: Record<string, Record<Lang, string>> = {
  market: { en: 'Market', sw: 'Soko', lg: 'Akatale' },
  cart: { en: 'Cart', sw: 'Kikapu', lg: 'Ekitebe' },
  orders: { en: 'Orders', sw: 'Oda', lg: 'Order' },
  account: { en: 'Account', sw: 'Akaunti', lg: 'Akawunti' },
  search: { en: 'Search produce…', sw: 'Tafuta mazao…', lg: 'Noonya ebirime…' },
  addToCart: { en: 'Add to cart', sw: 'Weka kikapuni', lg: 'Yongera mu kitebe' },
  checkout: { en: 'Checkout', sw: 'Lipa', lg: 'Wa ssente' },
  payNow: { en: 'PAY NOW', sw: 'LIPA SASA', lg: 'WA SSENTE KATI' },
  placeOrder: { en: 'Place order', sw: 'Weka oda', lg: 'Teekawo order' },
  signIn: { en: 'Sign in', sw: 'Ingia', lg: 'Yingira' },
  signOut: { en: 'Sign out', sw: 'Toka', lg: 'Fuluma' },
  language: { en: 'Language', sw: 'Lugha', lg: 'Olulimi' },
  deliveryAddress: { en: 'Delivery address', sw: 'Anwani ya kupelekewa', lg: 'Addiresi y’okutuusaako' },
  total: { en: 'Total', sw: 'Jumla', lg: 'Omugatte' },
  track: { en: 'Track order', sw: 'Fuatilia oda', lg: 'Goberera order' },
  empty: { en: 'Your cart is empty.', sw: 'Kikapu chako ni tupu.', lg: 'Ekitebe kyo kikalu.' },
};

const Ctx = createContext<{ lang: Lang; setLang: (l: Lang) => void; t: (k: string) => string }>(null as any);
export const useI18n = () => useContext(Ctx);

export function I18nProvider({ children }: { children: React.ReactNode }) {
  const [lang, set] = useState<Lang>('en');
  useEffect(() => { AsyncStorage.getItem('ab_lang').then((v) => v && set(v as Lang)).catch(() => {}); }, []);
  const setLang = (l: Lang) => { set(l); AsyncStorage.setItem('ab_lang', l).catch(() => {}); };
  const t = (k: string) => D[k]?.[lang] ?? D[k]?.en ?? k;
  return <Ctx.Provider value={{ lang, setLang, t }}>{children}</Ctx.Provider>;
}
