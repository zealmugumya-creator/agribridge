import React from 'react';
import { Image, Pressable, StyleSheet, View } from 'react-native';
import type { Listing } from './api';
import { BG, BORDER, CARD, GREEN, INK, MUTED } from './config';
import { Text, ugx } from './ui';

export const GREEN_LIGHT = '#5BFF9E';

export function SectionHead({ title, onSee }: { title: string; onSee?: () => void }) {
  return (
    <View style={s.head}>
      <Text style={s.headT}>{title}</Text>
      {onSee ? <Text style={s.see} onPress={onSee}>See All ›</Text> : null}
    </View>
  );
}

export function ProductCard({ item, onOpen, onAdd }: { item: Listing; onOpen: () => void; onAdd: () => void }) {
  const verified = item.is_verified || item.farmers?.is_verified;
  const inStock = item.quantity_kg == null || item.quantity_kg > 0;
  const hasImg = !!item.image_url?.startsWith('http');
  return (
    <Pressable style={s.card} onPress={onOpen}>
      <View style={s.imgBox}>
        {hasImg ? <Image source={{ uri: item.image_url }} style={s.img} resizeMode="cover" /> : <Text style={{ fontSize: 40 }}>🌾</Text>}
        {verified ? <View style={s.badge}><Text style={s.badgeT}>✓ VERIFIED</Text></View> : null}
        <View style={s.fav}><Text style={{ color: MUTED, fontSize: 15 }}>♡</Text></View>
      </View>
      <View style={s.body}>
        <Text style={s.name} numberOfLines={2}>{item.crop_name}</Text>
        <Text style={s.farmer} numberOfLines={1}>🌾 {item.farmers?.full_name || item.farmer_name || 'Ugandan Farmer'}</Text>
        {item.district ? <Text style={s.farmer} numberOfLines={1}>📍 {item.district}</Text> : null}
        <Text style={s.price}>{ugx(item.price_per_kg)}<Text style={s.per}> /{item.unit || 'kg'}</Text></Text>
        <View style={[s.stock, !inStock && { backgroundColor: '#3a1414' }]}>
          <Text style={[s.stockT, !inStock && { color: '#ff6b6b' }]}>{inStock ? 'In stock' : 'Sold out'}</Text>
        </View>
      </View>
      <Pressable style={[s.add, !inStock && { opacity: 0.4 }]} disabled={!inStock} onPress={onAdd}>
        <Text style={s.addT}>+ Add</Text>
      </Pressable>
    </Pressable>
  );
}

const s = StyleSheet.create({
  head: { paddingHorizontal: 16, paddingTop: 14, paddingBottom: 6, flexDirection: 'row', justifyContent: 'space-between', alignItems: 'center' },
  headT: { fontSize: 16, fontWeight: '800', color: '#fff' },
  see: { fontSize: 13, fontWeight: '700', color: GREEN_LIGHT },
  card: { flex: 1, margin: 6, backgroundColor: CARD, borderWidth: 1, borderColor: BORDER, borderRadius: 16, overflow: 'hidden' },
  imgBox: { width: '100%', aspectRatio: 1, backgroundColor: '#0f1d14', alignItems: 'center', justifyContent: 'center' },
  img: { width: '100%', height: '100%' },
  badge: { position: 'absolute', top: 8, left: 8, backgroundColor: GREEN, borderRadius: 14, paddingHorizontal: 9, paddingVertical: 4 },
  badgeT: { color: INK, fontSize: 10, fontWeight: '800' },
  fav: { position: 'absolute', top: 8, right: 8, width: 28, height: 28, borderRadius: 14, backgroundColor: 'rgba(0,0,0,.45)', alignItems: 'center', justifyContent: 'center' },
  body: { padding: 10, paddingBottom: 6, gap: 3 },
  name: { fontSize: 14.5, fontWeight: '700', color: '#fff' },
  farmer: { fontSize: 11.5, color: MUTED },
  price: { fontSize: 16, fontWeight: '800', color: GREEN_LIGHT, marginTop: 4 },
  per: { fontSize: 11, color: MUTED, fontWeight: '500' },
  stock: { alignSelf: 'flex-start', backgroundColor: '#0f2a1a', borderRadius: 12, paddingHorizontal: 10, paddingVertical: 3, marginTop: 4 },
  stockT: { color: GREEN, fontSize: 11, fontWeight: '700' },
  add: { margin: 10, marginTop: 4, backgroundColor: GREEN, borderRadius: 10, paddingVertical: 9, alignItems: 'center' },
  addT: { color: INK, fontWeight: '800', fontSize: 14 },
});

// Row-style product card used on the Market page (same as the installed website app).
export function RowCard({ item, onOpen, onAdd, refPrice }: { item: Listing; onOpen: () => void; onAdd: () => void; refPrice?: number | null }) {
  const hasImg = !!item.image_url?.startsWith('http');
  const inStock = item.quantity_kg == null || item.quantity_kg > 0;
  const pct = refPrice ? Math.round(((item.price_per_kg - refPrice) / refPrice) * 100) : null;
  return (
    <Pressable style={r.card} onPress={onOpen}>
      {hasImg ? <Image source={{ uri: item.image_url }} style={r.img} /> : <View style={[r.img, { alignItems: 'center', justifyContent: 'center', backgroundColor: '#12301f' }]}><Text style={{ fontSize: 40 }}>🌾</Text></View>}
      <View style={{ flex: 1 }}>
        <Text style={r.name} numberOfLines={1}>{item.crop_name}</Text>
        <Text style={r.price}>{ugx(item.price_per_kg)}<Text style={r.per}> /{item.unit || 'kg'}</Text></Text>
        <Text style={r.sub} numberOfLines={1}>{item.farmers?.full_name || item.farmer_name || 'Ugandan Farmer'}</Text>
        <Text style={r.sub} numberOfLines={1}>📍 {item.district || 'Uganda'}{item.quantity_kg ? ` · ${item.quantity_kg} kg` : ''}</Text>
        {pct != null && pct !== 0 ? <Text style={[r.cmp, pct > 0 && { color: '#ffb300' }]}>{Math.abs(pct)}% {pct < 0 ? 'below market ✓' : 'above market'}</Text> : null}
        <Text style={r.sub}>🚚 Delivers</Text>
      </View>
      <Pressable style={[r.plus, !inStock && { opacity: 0.35 }]} disabled={!inStock} onPress={onAdd}><Text style={{ color: INK, fontSize: 34, fontWeight: '300', marginTop: -3 }}>+</Text></Pressable>
    </Pressable>
  );
}
const r = StyleSheet.create({
  card: { flexDirection: 'row', alignItems: 'center', gap: 14, backgroundColor: '#0c150f', borderWidth: 1, borderColor: BORDER, borderRadius: 26, padding: 16, marginBottom: 14 },
  img: { width: 110, height: 110, borderRadius: 18 },
  name: { fontSize: 22, fontWeight: '800', color: '#fff' },
  price: { fontSize: 24, fontWeight: '800', color: '#17e06b', marginTop: 2 },
  per: { fontSize: 15, color: MUTED, fontWeight: '500' },
  sub: { fontSize: 16, color: MUTED, marginTop: 2 },
  cmp: { fontSize: 16, color: '#17e06b', fontWeight: '700', marginTop: 2 },
  plus: { width: 62, height: 62, borderRadius: 20, backgroundColor: '#25e87b', alignItems: 'center', justifyContent: 'center', shadowColor: '#17e06b', shadowOpacity: 0.5, shadowRadius: 12, elevation: 6 },
});
