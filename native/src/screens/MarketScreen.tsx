import React, { useCallback, useEffect, useMemo, useState } from 'react';
import { ActivityIndicator, FlatList, Pressable, RefreshControl, ScrollView, StyleSheet, View } from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';
import { getListings, getLiveBoard, Listing } from '../api';
import { RowCard } from '../components';
import { BG, BORDER, CARD, GREEN, INK, MUTED } from '../config';
import { useCart } from '../cart';
import { HEAD, Text, TextInput } from '../ui';
import { toLine } from './HomeScreen';

const FILTERS: [string, string][] = [['all', 'All'], ['vegetables', 'Vegetables'], ['fruits', 'Fruits'], ['staples', 'Staples'], ['cash crops', 'Cash Crops'], ['organic', '🌱 Organic'], ['verified', '✅ Verified']];

export default function MarketScreen({ navigation }: any) {
  const { add } = useCart();
  const [items, setItems] = useState<Listing[]>([]);
  const [q, setQ] = useState('');
  const [f, setF] = useState('all');
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [err, setErr] = useState('');
  const [refs, setRefs] = useState<Record<string, number>>({});
  useEffect(() => { getLiveBoard().then((j) => { const m: Record<string, number> = {}; (j.rows || []).forEach((r) => { if (r.ref_price) m[r.crop.toLowerCase()] = r.ref_price; }); setRefs(m); }).catch(() => {}); }, []);
  const load = useCallback(async () => {
    try { setErr(''); setItems(await getListings()); } catch (e: any) { setErr(e.message); }
    setLoading(false); setRefreshing(false);
  }, []);
  useEffect(() => { load(); }, [load]);

  const shown = useMemo(() => {
    let r = items;
    if (f === 'organic') r = r.filter((l) => l.is_organic);
    else if (f === 'verified') r = r.filter((l) => l.is_verified || l.farmers?.is_verified);
    else if (f !== 'all') r = r.filter((l) => (l.category || '').toLowerCase() === f);
    const t = q.trim().toLowerCase();
    if (t) r = r.filter((l) => (l.crop_name || '').toLowerCase().includes(t) || (l.district || '').toLowerCase().includes(t) || (l.farmers?.full_name || '').toLowerCase().includes(t));
    return r;
  }, [items, f, q]);

  return (
    <SafeAreaView style={{ flex: 1, backgroundColor: BG }} edges={[]}>
      <View style={{ paddingHorizontal: 16, paddingTop: 14 }}>
        <View style={{ flexDirection: 'row', justifyContent: 'space-between', marginBottom: 14 }}>
          {([['🌿', 'Crops', () => setF('all')], ['🐄', 'Livestock', () => navigation.navigate('Animals')], ['🚜', 'Equipment', () => navigation.navigate('Supply', { category: 'equipment' })], ['🌱', 'Seeds', () => navigation.navigate('Supply', { category: 'seeds' })]] as any[]).map(([ic, l, go]) => (
            <Pressable key={l} style={{ alignItems: 'center', width: '24%' }} onPress={go}>
              <View style={s.cat}><Text style={{ fontSize: 34 }}>{ic}</Text></View>
              <Text style={{ color: MUTED, fontSize: 15, marginTop: 6 }}>{l}</Text>
            </Pressable>
          ))}
        </View>
        <TextInput style={s.search} placeholder="Search produce, farmer, district…" value={q} onChangeText={setQ} />
        <View style={{ flexDirection: 'row', justifyContent: 'space-between', alignItems: 'baseline', marginBottom: 10 }}>
          <Text style={{ fontFamily: HEAD, fontSize: 22, color: '#fff' }}>Featured Products</Text>
          <Text style={{ color: GREEN, fontWeight: '700', fontSize: 16 }} onPress={() => { setRefreshing(true); load(); }}>Refresh ›</Text>
        </View>
      </View>
      {loading ? <ActivityIndicator style={{ marginTop: 40 }} size="large" color={GREEN} /> : (
        <FlatList
          data={shown}
          keyExtractor={(l) => l.id}
          contentContainerStyle={{ paddingHorizontal: 16, paddingBottom: 150 }}
          initialNumToRender={6}
          maxToRenderPerBatch={6}
          windowSize={7}
          refreshControl={<RefreshControl refreshing={refreshing} tintColor={GREEN} onRefresh={() => { setRefreshing(true); load(); }} />}
          ListHeaderComponent={err ? <Text style={s.err}>{err} — pull down to retry</Text> : undefined}
          ListEmptyComponent={<Text style={s.empty}>No produce found.</Text>}
          renderItem={({ item }) => <RowCard item={item} refPrice={refs[(item.crop_name || '').toLowerCase()]} onOpen={() => navigation.navigate('Detail', { listing: item })} onAdd={() => add(toLine(item))} />}
        />
      )}
    </SafeAreaView>
  );
}

const s = StyleSheet.create({
  h: { fontSize: 22, fontWeight: '800', color: '#fff' },
  sub: { fontSize: 12.5, color: MUTED, marginTop: 2, marginBottom: 10 },
  cat: { width: 74, height: 74, borderRadius: 24, backgroundColor: '#0c150f', borderWidth: 1, borderColor: BORDER, alignItems: 'center', justifyContent: 'center' },
  search: { backgroundColor: CARD, borderWidth: 1.5, borderColor: BORDER, borderRadius: 14, paddingVertical: 11, paddingHorizontal: 14, fontSize: 14.5, marginBottom: 10 },
  chip: { paddingHorizontal: 14, paddingVertical: 8, borderRadius: 20, backgroundColor: CARD, borderWidth: 1, borderColor: BORDER },
  chipOn: { backgroundColor: GREEN, borderColor: GREEN },
  chipT: { fontSize: 13, fontWeight: '700', color: MUTED },
  empty: { textAlign: 'center', color: MUTED, marginTop: 40 },
  err: { color: '#ff6b6b', margin: 8 },
});
