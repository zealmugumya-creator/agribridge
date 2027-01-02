import React, { useCallback, useEffect, useMemo, useState } from 'react';
import { ActivityIndicator, FlatList, Image, Pressable, RefreshControl, ScrollView, StyleSheet, View } from 'react-native';
import { BG, BORDER, CARD, GREEN, INK, MUTED } from '../config';
import { useCart } from '../cart';
import { Text, TextInput } from '../ui';
import { SUPPLY_LABEL, SupplyItem, getSupplyItems, supplyImg, supplyLine } from '../api_supply';

const AMBER = '#FFA726';
const FILTERS: [string, string][] = [['all', 'All'], ['seeds', '🌱 Seeds'], ['fertilizer', '🧪 Fertilizer'], ['pesticide', '🛡️ Pesticides'], ['tool', '🔧 Tools'], ['animal_supply', '🐄 Animal Care']];

export default function SupplyScreen({ navigation, route }: any) {
  const { add } = useCart();
  const [items, setItems] = useState<SupplyItem[]>([]);
  const [q, setQ] = useState('');
  const [f, setF] = useState<string>(route?.params?.category || 'all');
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [added, setAdded] = useState('');
  const load = useCallback(async () => { setItems(await getSupplyItems()); setLoading(false); setRefreshing(false); }, []);
  useEffect(() => { load(); }, [load]);
  useEffect(() => { if (route?.params?.category) setF(route.params.category); }, [route?.params?.category]);

  const shown = useMemo(() => {
    let r = items;
    if (f !== 'all') r = r.filter((i) => i.cat === f);
    const t = q.trim().toLowerCase();
    if (t) r = r.filter((i) => i.name.toLowerCase().includes(t) || i.brand.toLowerCase().includes(t) || i.desc.toLowerCase().includes(t));
    return r;
  }, [items, f, q]);

  const header = (
    <View>
      <View style={s.head}>
        <Text style={s.h2}>🏪 Agriculture Supply Store</Text>
        <Text style={s.sub}>Seeds, fertilizers, tools, pesticides & animal care products — delivered to your farm</Text>
      </View>
      <TextInput style={s.search} placeholder="Search seeds, fertilizer, animal care…" value={q} onChangeText={setQ} />
      <ScrollView horizontal showsHorizontalScrollIndicator={false} contentContainerStyle={{ paddingHorizontal: 12, gap: 8, paddingBottom: 10 }}>
        {FILTERS.map(([k, l]) => {
          const amber = k === 'animal_supply';
          const on = f === k;
          return (
            <Pressable key={k} style={[s.chip, on && (amber ? { backgroundColor: AMBER, borderColor: AMBER } : s.chipOn)]} onPress={() => setF(k)}>
              <Text style={[s.chipT, on && { color: INK }]}>{l}</Text>
            </Pressable>
          );
        })}
      </ScrollView>
    </View>
  );

  return (
    <View style={{ flex: 1, backgroundColor: BG }}>
      {loading ? <ActivityIndicator style={{ marginTop: 40 }} size="large" color={GREEN} /> : (
        <FlatList
          data={shown}
          numColumns={2}
          keyExtractor={(i, ix) => (i.id || i.name) + ix}
          contentContainerStyle={{ paddingHorizontal: 6, paddingBottom: 24 }}
          ListHeaderComponent={header}
          refreshControl={<RefreshControl refreshing={refreshing} tintColor={GREEN} onRefresh={() => { setRefreshing(true); load(); }} />}
          ListEmptyComponent={<Text style={s.empty}>📦 No products match. Try a different filter.</Text>}
          renderItem={({ item }) => {
            const src = supplyImg(item.img);
            const meta = [item.brand ? '🏷️ ' + item.brand : '', item.supplier ? '🏪 ' + item.supplier : '', item.stock != null && (item.stock as any) !== '' ? '📦 ' + Number(item.stock).toLocaleString('en-US') + ' in stock' : ''].filter(Boolean).join(' · ');
            const key = item.id || item.name;
            return (
              <Pressable style={s.card} onPress={() => navigation.navigate('SupplyDetail', { product: item })}>
                <View style={s.imgBox}>
                  {src ? <Image source={{ uri: src }} style={s.img} /> : <Text style={{ fontSize: 16, fontWeight: '700' }}>{SUPPLY_LABEL[item.cat] || '📦'}</Text>}
                </View>
                <View style={{ padding: 10, gap: 4 }}>
                  <Text style={s.tag}>{item.badge || SUPPLY_LABEL[item.cat] || ''}</Text>
                  <Text style={s.name} numberOfLines={2}>{item.name}</Text>
                  <Text style={s.desc} numberOfLines={3}>{item.desc}</Text>
                  <Text style={s.meta} numberOfLines={2}>{meta || 'Per ' + item.unit}</Text>
                  <Text style={s.price}>UGX {item.price.toLocaleString('en-US')}</Text>
                  <Text style={s.unit}>per {item.unit}</Text>
                </View>
                <Pressable style={s.add} onPress={() => { add(supplyLine(item)); setAdded(key); setTimeout(() => setAdded(''), 1200); }}>
                  <Text style={s.addT}>{added === key ? '✓ Added' : '🛒 Order'}</Text>
                </Pressable>
              </Pressable>
            );
          }}
        />
      )}
    </View>
  );
}

const s = StyleSheet.create({
  head: { padding: 14, paddingBottom: 6 },
  h2: { fontSize: 20, fontWeight: '800' },
  sub: { fontSize: 12.5, color: MUTED, marginTop: 4 },
  search: { backgroundColor: CARD, borderWidth: 1.5, borderColor: BORDER, borderRadius: 14, paddingVertical: 11, paddingHorizontal: 14, fontSize: 14.5, margin: 8 },
  chip: { paddingHorizontal: 14, paddingVertical: 8, borderRadius: 20, backgroundColor: CARD, borderWidth: 1, borderColor: BORDER },
  chipOn: { backgroundColor: GREEN, borderColor: GREEN },
  chipT: { fontSize: 13, fontWeight: '700', color: MUTED },
  card: { flex: 1, margin: 6, backgroundColor: CARD, borderWidth: 1, borderColor: BORDER, borderRadius: 16, overflow: 'hidden' },
  imgBox: { width: '100%', height: 110, backgroundColor: '#0f1d14', alignItems: 'center', justifyContent: 'center' },
  img: { width: '100%', height: '100%' },
  tag: { fontSize: 11, fontWeight: '800', color: GREEN },
  name: { fontSize: 14.5, fontWeight: '700' },
  desc: { fontSize: 12, color: MUTED, lineHeight: 16 },
  meta: { fontSize: 11.5, color: MUTED },
  price: { fontSize: 16, fontWeight: '800', color: '#5BFF9E', marginTop: 2 },
  unit: { fontSize: 11, color: MUTED },
  add: { margin: 10, marginTop: 2, backgroundColor: GREEN, borderRadius: 10, paddingVertical: 9, alignItems: 'center' },
  addT: { color: INK, fontWeight: '800', fontSize: 14 },
  empty: { textAlign: 'center', color: MUTED, marginTop: 40 },
});
