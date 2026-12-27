import React, { useCallback, useEffect, useMemo, useState } from 'react';
import { ActivityIndicator, FlatList, Pressable, RefreshControl, ScrollView, StyleSheet, View } from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';
import { getListings, Listing } from '../api';
import { ProductCard } from '../components';
import { BG, BORDER, CARD, GREEN, INK, MUTED } from '../config';
import { useCart } from '../cart';
import { Text, TextInput } from '../ui';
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
    <SafeAreaView style={{ flex: 1, backgroundColor: BG }} edges={['top']}>
      <View style={{ paddingHorizontal: 16, paddingTop: 12 }}>
        <Text style={s.h}>🛒 Marketplace</Text>
        <Text style={s.sub}>Fresh produce direct from Ugandan farms — zero middlemen</Text>
        <TextInput style={s.search} placeholder="Search produce, farmer, district…" value={q} onChangeText={setQ} />
      </View>
      <View style={{ height: 46 }}>
        <ScrollView horizontal showsHorizontalScrollIndicator={false} contentContainerStyle={{ paddingHorizontal: 16, gap: 8, alignItems: 'center' }}>
          {FILTERS.map(([k, l]) => (
            <Pressable key={k} style={[s.chip, f === k && s.chipOn]} onPress={() => setF(k)}>
              <Text style={[s.chipT, f === k && { color: INK }]}>{l}</Text>
            </Pressable>
          ))}
        </ScrollView>
      </View>
      {loading ? <ActivityIndicator style={{ marginTop: 40 }} size="large" color={GREEN} /> : (
        <FlatList
          data={shown}
          numColumns={2}
          keyExtractor={(l) => l.id}
          contentContainerStyle={{ paddingHorizontal: 10, paddingBottom: 24 }}
          initialNumToRender={6}
          maxToRenderPerBatch={6}
          windowSize={7}
          refreshControl={<RefreshControl refreshing={refreshing} tintColor={GREEN} onRefresh={() => { setRefreshing(true); load(); }} />}
          ListHeaderComponent={err ? <Text style={s.err}>{err} — pull down to retry</Text> : undefined}
          ListEmptyComponent={<Text style={s.empty}>No produce found.</Text>}
          renderItem={({ item }) => <ProductCard item={item} onOpen={() => navigation.navigate('Detail', { listing: item })} onAdd={() => add(toLine(item))} />}
        />
      )}
    </SafeAreaView>
  );
}

const s = StyleSheet.create({
  h: { fontSize: 22, fontWeight: '800', color: '#fff' },
  sub: { fontSize: 12.5, color: MUTED, marginTop: 2, marginBottom: 10 },
  search: { backgroundColor: CARD, borderWidth: 1.5, borderColor: BORDER, borderRadius: 14, paddingVertical: 11, paddingHorizontal: 14, fontSize: 14.5, marginBottom: 10 },
  chip: { paddingHorizontal: 14, paddingVertical: 8, borderRadius: 20, backgroundColor: CARD, borderWidth: 1, borderColor: BORDER },
  chipOn: { backgroundColor: GREEN, borderColor: GREEN },
  chipT: { fontSize: 13, fontWeight: '700', color: MUTED },
  empty: { textAlign: 'center', color: MUTED, marginTop: 40 },
  err: { color: '#ff6b6b', margin: 8 },
});
