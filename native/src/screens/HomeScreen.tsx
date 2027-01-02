import React, { useCallback, useEffect, useMemo, useState } from 'react';
import { ActivityIndicator, FlatList, Image, Pressable, RefreshControl, ScrollView, StyleSheet, View } from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';
import { getListings, Listing } from '../api';
import { ProductCard, SectionHead, GREEN_LIGHT } from '../components';
import { BG, BORDER, CARD, GREEN, INK, MUTED } from '../config';
import { useCart } from '../cart';
import { Text, TextInput } from '../ui';

const CATS: [string, string, string][] = [
  ['all', '🌿', 'All'], ['vegetables', '🥦', 'Veggies'], ['fruits', '🍌', 'Fruits'], ['staples', '🌽', 'Staples'],
  ['grains', '🌾', 'Grains'], ['livestock', '🐄', 'Livestock'], ['dairy', '🥛', 'Dairy'], ['organic', '🌱', 'Organic'],
];

export function toLine(l: Listing) {
  return { id: l.id, name: l.crop_name, price: l.price_per_kg, qty: 1, unit: l.unit || 'kg', farmerId: l.farmer_id };
}

export default function HomeScreen({ navigation }: any) {
  const { add, lines } = useCart();
  const [items, setItems] = useState<Listing[]>([]);
  const [q, setQ] = useState('');
  const [cat, setCat] = useState('all');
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
    if (cat === 'organic') r = r.filter((l) => l.is_organic);
    else if (cat !== 'all' && cat !== 'livestock' && cat !== 'dairy') r = r.filter((l) => (l.category || '').toLowerCase().includes(cat === 'grains' ? 'grain' : cat));
    if (q.trim()) r = r.filter((l) => (l.crop_name || '').toLowerCase().includes(q.trim().toLowerCase()));
    return r;
  }, [items, cat, q]);

  const open = (l: Listing) => navigation.navigate('Detail', { listing: l });
  const featured = shown.slice(0, 6);
  const more = shown.slice(6, 12);
  const recent = shown.slice(12, 24);
  const grid = (list: Listing[]) => (
    <View style={s.grid}>
      {list.map((l) => <View key={l.id} style={s.cell}><ProductCard item={l} onOpen={() => open(l)} onAdd={() => add(toLine(l))} /></View>)}
    </View>
  );

  return (
    <SafeAreaView style={{ flex: 1, backgroundColor: BG }} edges={[]}>
      <ScrollView refreshControl={<RefreshControl refreshing={refreshing} tintColor={GREEN} onRefresh={() => { setRefreshing(true); load(); }} />} contentContainerStyle={{ paddingBottom: 150, paddingTop: 8 }}>
        <View style={s.top}>
          <View style={{ flex: 1 }}>
            <Text style={s.locLabel}>📍 DELIVERY TO</Text>
            <Text style={s.city}>Kampala, Uganda <Text style={{ color: GREEN, fontSize: 13 }}>›</Text></Text>
          </View>
          <Pressable style={s.iconBtn} onPress={() => navigation.navigate('Alerts')}><Text style={s.ico}>🔔</Text></Pressable>
          <Pressable style={s.iconBtn} onPress={() => navigation.navigate('Cart')}>
            <Text style={s.ico}>🛒</Text>
            {lines.length ? <View style={s.badge}><Text style={s.badgeT}>{lines.length}</Text></View> : null}
          </Pressable>
        </View>

        <View style={s.search}>
          <Text style={s.searchIc}>🔍</Text>
          <TextInput style={s.searchIn} placeholder="Search fresh produce, farmers…" value={q} onChangeText={setQ} />
        </View>

        <View style={s.hero}>
          <Image source={{ uri: 'https://images.unsplash.com/photo-1595273670150-bd0c3c392e46?w=800&q=75' }} style={s.heroImg} />
          <View style={s.heroShade} />
          <View style={{ padding: 18 }}>
            <Text style={s.heroTag}>🌱 FARM FRESH · ZERO MIDDLEMEN</Text>
            <Text style={s.heroTitle}>Support Local <Text style={{ color: '#a8f5c0' }}>Farmers</Text>,{'\n'}Eat Fresh Today</Text>
            <Pressable style={s.heroBtn} onPress={() => navigation.navigate('Market')}><Text style={s.heroBtnT}>Shop Now ›</Text></Pressable>
          </View>
        </View>

        <ScrollView horizontal showsHorizontalScrollIndicator={false} contentContainerStyle={s.cats}>
          {CATS.map(([k, ic, lbl]) => (
            <Pressable key={k} style={s.cat} onPress={() => (k === 'livestock' ? navigation.navigate('Animals') : setCat(k))}>
              <View style={[s.catIc, cat === k && s.catOn]}><Text style={{ fontSize: 24 }}>{ic}</Text></View>
              <Text style={[s.catLbl, cat === k && { color: GREEN_LIGHT }]}>{lbl}</Text>
            </Pressable>
          ))}
        </ScrollView>

        {loading ? <ActivityIndicator style={{ marginTop: 30 }} size="large" color={GREEN} /> : (
          <>
            {!!err && <Text style={s.err}>{err} — pull down to retry</Text>}
            <SectionHead title="Featured Products" onSee={() => navigation.navigate('Market')} />
            {featured.length ? grid(featured) : <Text style={s.empty}>No produce found.</Text>}

            <View style={s.promo}>
              <Text style={{ fontSize: 24 }}>🐄</Text>
              <View style={{ flex: 1 }}>
                <Text style={s.promoT}>Animals Marketplace</Text>
                <Text style={s.promoS}>Cattle, goats and poultry — direct from farmers</Text>
              </View>
              <Pressable style={s.promoBtn} onPress={() => navigation.navigate('Animals')}><Text style={s.promoBtnT}>Browse 🐄</Text></Pressable>
            </View>

            {more.length ? (<><SectionHead title="More Fresh Picks" onSee={() => navigation.navigate('Market')} />{grid(more)}</>) : null}
            {recent.length ? (<><SectionHead title="Fresh Arrivals" onSee={() => navigation.navigate('Market')} />{grid(recent)}</>) : null}
          </>
        )}
      </ScrollView>
    </SafeAreaView>
  );
}

const s = StyleSheet.create({
  top: { flexDirection: 'row', alignItems: 'center', paddingHorizontal: 16, paddingTop: 12, paddingBottom: 8, gap: 8 },
  locLabel: { fontSize: 11, letterSpacing: 0.7, color: MUTED, fontWeight: '700' },
  city: { fontSize: 15, fontWeight: '800', color: '#fff' },
  iconBtn: { width: 40, height: 40, borderRadius: 12, backgroundColor: CARD, borderWidth: 1, borderColor: BORDER, alignItems: 'center', justifyContent: 'center' },
  ico: { fontSize: 17 },
  badge: { position: 'absolute', top: -5, right: -5, minWidth: 17, height: 17, borderRadius: 9, backgroundColor: '#f44336', alignItems: 'center', justifyContent: 'center', borderWidth: 2, borderColor: BG },
  badgeT: { color: '#fff', fontSize: 9.5, fontWeight: '800' },
  search: { marginHorizontal: 16, marginTop: 2, marginBottom: 12, justifyContent: 'center' },
  searchIc: { position: 'absolute', left: 14, zIndex: 1, fontSize: 15 },
  searchIn: { backgroundColor: CARD, borderWidth: 1.5, borderColor: BORDER, borderRadius: 14, paddingVertical: 11, paddingLeft: 42, paddingRight: 14, fontSize: 14.5 },
  hero: { marginHorizontal: 16, marginBottom: 14, borderRadius: 20, overflow: 'hidden', minHeight: 140, backgroundColor: '#0f3d20', justifyContent: 'center' },
  heroImg: { ...StyleSheet.absoluteFill, opacity: 0.5 },
  heroShade: { ...StyleSheet.absoluteFill, backgroundColor: 'rgba(8,60,28,.55)' },
  heroTag: { fontSize: 11, fontWeight: '800', letterSpacing: 0.8, color: '#a8f5c0', marginBottom: 6 },
  heroTitle: { fontSize: 20, fontWeight: '800', color: '#fff', lineHeight: 25, marginBottom: 10 },
  heroBtn: { alignSelf: 'flex-start', backgroundColor: 'rgba(255,255,255,.18)', borderRadius: 20, paddingHorizontal: 14, paddingVertical: 8 },
  heroBtnT: { color: '#fff', fontWeight: '800', fontSize: 13 },
  cats: { paddingHorizontal: 16, paddingBottom: 4, gap: 8 },
  cat: { alignItems: 'center', gap: 5, minWidth: 60 },
  catIc: { width: 54, height: 54, borderRadius: 16, backgroundColor: CARD, borderWidth: 1, borderColor: BORDER, alignItems: 'center', justifyContent: 'center' },
  catOn: { backgroundColor: 'rgba(23,224,107,.14)', borderColor: GREEN },
  catLbl: { fontSize: 11, fontWeight: '700', color: MUTED },
  grid: { flexDirection: 'row', flexWrap: 'wrap', paddingHorizontal: 10 },
  cell: { width: '50%', flexDirection: 'row' },
  empty: { textAlign: 'center', color: MUTED, marginVertical: 30 },
  err: { color: '#ff6b6b', marginHorizontal: 16, marginTop: 10 },
  promo: { marginHorizontal: 16, marginTop: 8, marginBottom: 4, backgroundColor: 'rgba(255,143,0,.12)', borderWidth: 1, borderColor: 'rgba(255,143,0,.25)', borderRadius: 14, padding: 13, flexDirection: 'row', alignItems: 'center', gap: 12 },
  promoT: { fontWeight: '800', fontSize: 14, color: '#FFC24B' },
  promoS: { fontSize: 12, color: MUTED, marginTop: 1 },
  promoBtn: { backgroundColor: '#FFC24B', borderRadius: 10, paddingHorizontal: 12, paddingVertical: 8 },
  promoBtnT: { color: '#000', fontWeight: '800', fontSize: 12 },
});
