import React, { createContext, useContext, useEffect, useState } from 'react';
import AsyncStorage from '@react-native-async-storage/async-storage';
import type { CartLine } from './api';

type Ctx = {
  lines: CartLine[];
  add: (l: CartLine) => void;
  setQty: (id: string, qty: number) => void;
  clear: () => void;
  total: number;
};
const CartCtx = createContext<Ctx>(null as any);
export const useCart = () => useContext(CartCtx);
const KEY = 'ab_cart_v1';

export function CartProvider({ children }: { children: React.ReactNode }) {
  const [lines, setLines] = useState<CartLine[]>([]);
  const [ready, setReady] = useState(false);

  useEffect(() => {
    AsyncStorage.getItem(KEY)
      .then((v) => v && setLines(JSON.parse(v)))
      .catch(() => {})
      .finally(() => setReady(true));
  }, []);
  useEffect(() => {
    if (ready) AsyncStorage.setItem(KEY, JSON.stringify(lines)).catch(() => {});
  }, [lines, ready]);

  const add = (l: CartLine) =>
    setLines((cur) => {
      const f = cur.find((x) => x.id === l.id);
      return f ? cur.map((x) => (x.id === l.id ? { ...x, qty: x.qty + l.qty } : x)) : [...cur, l];
    });
  const setQty = (id: string, qty: number) =>
    setLines((cur) => (qty <= 0 ? cur.filter((x) => x.id !== id) : cur.map((x) => (x.id === id ? { ...x, qty } : x))));
  const clear = () => setLines([]);
  const total = lines.reduce((s, l) => s + l.price * l.qty, 0);
  return <CartCtx.Provider value={{ lines, add, setQty, clear, total }}>{children}</CartCtx.Provider>;
}
