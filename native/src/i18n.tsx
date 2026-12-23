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
  email: { en: 'Email', sw: 'Barua pepe', lg: 'Email' },
  password: { en: 'Password', sw: 'Nenosiri', lg: 'Ekigambo ky’ekyama' },
  google: { en: 'Continue with Google', sw: 'Endelea na Google', lg: 'Weyongere ne Google' },
  newHere: { en: 'New here? Create an account', sw: 'Mgeni? Fungua akaunti', lg: 'Muggya? Yiguulawo akawunti' },
  payment: { en: 'Payment', sw: 'Malipo', lg: 'Okusasula' },
  phoneMoney: { en: 'Mobile money number', sw: 'Namba ya pesa ya simu', lg: 'Namba ya mobile money' },
  pinHint: { en: 'You will get a prompt on this phone to enter your PIN.', sw: 'Utapata ujumbe kwenye simu hii kuweka PIN yako.', lg: 'Ojja kufuna obubaka ku ssimu eno okussaamu PIN yo.' },
  noOrders: { en: 'No orders yet.', sw: 'Hakuna oda bado.', lg: 'Tewali order okuuka kati.' },
  receipt: { en: 'Receipt', sw: 'Risiti', lg: 'Risiiti' },
  notifications: { en: 'Notifications', sw: 'Arifa', lg: 'Obubaka' },
  privacy: { en: 'Privacy policy', sw: 'Sera ya faragha', lg: 'Enkola y’ebyama' },
  deleteAcc: { en: 'Delete my account', sw: 'Futa akaunti yangu', lg: 'Ggyawo akawunti yange' },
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
