import React, { useCallback, useEffect, useMemo, useState } from 'react';
import { ActivityIndicator, FlatList, Image, Pressable, RefreshControl, ScrollView, StyleSheet, View } from 'react-native';
import { Animal, animalEmoji, getAnimals } from '../api';
import { BG, BORDER, CARD, GREEN, INK, MUTED } from '../config';
import { useCart } from '../cart';
import { Text, TextInput, ugx } from '../ui';

const AMBER = '#FFA726';
const FILTERS: [string, string][] = [['all', 'All Animals'], ['livestock', '🐄 Livestock'], ['poultry', '🐔 Poultry'], ['dairy', '🥛 Dairy'], ['aqua', '🐟 Aquaculture'], ['apiary', '🐝 Beekeeping'], ['certified', '✅ MAAIF Certified']];
const LABEL: Record<string, string> = { livestock: '🐄 Livestock', poultry: '🐔 Poultry', dairy: '🥛 Dairy', aqua: '🐟 Aquaculture', apiary: '🐝 Beekeeping' };

export const animalLine = (a: Animal) => ({ id: a.id, name: a.name, price: Number(a.price), qty: 1, unit: a.unit || 'head', farmerId: a.farmer_id, category: 'animal' as const });

export default function AnimalsScreen({ navigation }: any) {
  const { add } = useCart();
  const [items, setItems] = useState<Animal[]>([]);
  const [q, setQ] = useState('');
  const [f, setF] = useState('all');
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [err, setErr] = useState('');
  const load = useCallback(async () => {
    try { setErr(''); setItems(await getAnimals()); } catch (e: any) { setErr(e.message); }
    setLoading(false); setRefreshing(false);
  }, []);
  useEffect(() => { load(); }, [load]);

  const shown = useMemo(() => {
    let r = items;
    if (f === 'certified') r = r.filter((a) => a.maaif_certified);
    else if (f !== 'all') r = r.filter((a) => a.category === f);
    const t = q.trim().toLowerCase();
    if (t) r = r.filter((a) => (a.name || '').toLowerCase().includes(t) || (a.species || '').toLowerCase().includes(t) || (a.district || '').toLowerCase().includes(t));
    return r;
  }, [items, f, q]);

  const header = (
    <View>
      <View style={s.hero}>
        <Image source={{ uri: 'https://images.unsplash.com/photo-1500595046743-cd271d694d30?w=900&q=75' }} style={[StyleSheet.absoluteFill, { opacity: 0.45 }]} />
        <View style={[StyleSheet.absoluteFill, { backgroundColor: 'rgba(60,35,0,.55)' }]} />
        <View style={{ padding: 18 }}>
          <Text style={s.tag}>🐾 Vet-Certified · MAAIF Approved</Text>
          <Text style={s.title}>Uganda's Finest <Text style={{ color: '#FFD28A' }}>Livestock</Text>,{'\n'}Direct from Farmers</Text>
        </View>
      </View>
      <View style={s.info}>
        <Text style={{ fontSize: 20 }}>🐾</Text>
        <View style={{ flex: 1 }}>
          <Text style={s.infoT}>Uganda Animal Farmers — Direct Market</Text>
          <Text style={s.infoS}>All animals vet-checked. Health certificates on purchase. Livestock transport available nationwide.</Text>
        </View>
      </View>
      <TextInput style={s.search} placeholder="Search cattle, goats, broilers…" value={q} onChangeText={setQ} />
      <ScrollView horizontal showsHorizontalScrollIndicator={false} contentContainerStyle={{ paddingHorizontal: 16, gap: 8, paddingBottom: 10 }}>
        {FILTERS.map(([k, l]) => (
          <Pressable key={k} style={[s.chip, f === k && s.chipOn]} onPress={() => setF(k)}><Text style={[s.chipT, f === k && { color: '#1a0f00' }]}>{l}</Text></Pressable>
        ))}
      </ScrollView>
      {err ? <Text style={s.err}>{err} — pull down to retry</Text> : null}
    </View>
  );

  return (
    <View style={{ flex: 1, backgroundColor: BG }}>
      {loading ? <ActivityIndicator style={{ marginTop: 40 }} size="large" color={AMBER} /> : (
        <FlatList
          data={shown}
          numColumns={2}
          keyExtractor={(a) => a.id}
          contentContainerStyle={{ paddingHorizontal: 10, paddingBottom: 24 }}
          initialNumToRender={6}
          windowSize={7}
          ListHeaderComponent={header}
          refreshControl={<RefreshControl refreshing={refreshing} tintColor={AMBER} onRefresh={() => { setRefreshing(true); load(); }} />}
          ListEmptyComponent={<Text style={s.empty}>🐄 No animals match. Try a different filter.</Text>}
          renderItem={({ item: a }) => {
            const qty = Number(a.qty) || 0;
            const out = qty < 1;
            return (
              <Pressable style={s.card} onPress={() => navigation.navigate('AnimalDetail', { animal: a })}>
                <View style={s.imgBox}>
                  {a.image_url?.startsWith('http') ? <Image source={{ uri: a.image_url }} style={s.img} /> : <Text style={{ fontSize: 44 }}>{animalEmoji(a.name)}</Text>}
                  <View style={s.badges}>
                    {a.maaif_certified ? <Text style={[s.b, { backgroundColor: '#43a047' }]}>✅ MAAIF</Text> : null}
                    {a.health_cert ? <Text style={[s.b, { backgroundColor: '#0288d1' }]}>🩺 Vet Cert</Text> : null}
                  </View>
                </View>
                <View style={{ padding: 10, gap: 3 }}>
                  <Text style={s.name} numberOfLines={2}>{a.name}</Text>
                  {LABEL[a.category || ''] ? <Text style={s.cat}>{LABEL[a.category || '']}</Text> : null}
                  <Text style={s.meta} numberOfLines={1}>{a.farmer_name || 'Local Farmer'}</Text>
                  {a.district ? <Text style={s.meta}>📍 {a.district}</Text> : null}
                  <Text style={s.price}>{ugx(Number(a.price))}<Text style={s.per}> /{a.unit || 'head'}</Text></Text>
                  <Text style={{ fontSize: 11.5, fontWeight: '700', color: out ? '#ff6b6b' : qty <= 3 ? AMBER : GREEN }}>{out ? 'None available' : qty <= 3 ? `Only ${qty} left` : `${qty} available`}</Text>
                </View>
                <Pressable style={[s.add, out && { opacity: 0.4 }]} disabled={out} onPress={() => add(animalLine(a))}>
                  <Text style={s.addT}>{out ? 'Out of stock' : '+ Add'}</Text>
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
  hero: { margin: 6, marginTop: 10, borderRadius: 20, overflow: 'hidden', minHeight: 130, backgroundColor: '#3a2300', justifyContent: 'center' },
  tag: { fontSize: 11, fontWeight: '800', color: '#FFD28A', marginBottom: 6 },
  title: { fontSize: 20, fontWeight: '800', color: '#fff', lineHeight: 25 },
  info: { margin: 6, marginTop: 8, flexDirection: 'row', gap: 12, alignItems: 'center', backgroundColor: 'rgba(255,143,0,.1)', borderWidth: 1, borderColor: 'rgba(255,143,0,.25)', borderRadius: 12, padding: 12 },
  infoT: { fontWeight: '800', fontSize: 13.5, color: '#fff' },
  infoS: { fontSize: 12, color: MUTED, marginTop: 2 },
  search: { backgroundColor: CARD, borderWidth: 1.5, borderColor: 'rgba(255,143,0,.35)', borderRadius: 14, paddingVertical: 11, paddingHorizontal: 14, fontSize: 14.5, margin: 6, marginBottom: 10 },
  chip: { paddingHorizontal: 14, paddingVertical: 8, borderRadius: 20, backgroundColor: CARD, borderWidth: 1, borderColor: BORDER },
  chipOn: { backgroundColor: AMBER, borderColor: AMBER },
  chipT: { fontSize: 13, fontWeight: '700', color: MUTED },
  card: { flex: 1, margin: 6, backgroundColor: CARD, borderWidth: 1, borderColor: BORDER, borderRadius: 16, overflow: 'hidden' },
  imgBox: { width: '100%', aspectRatio: 1, backgroundColor: '#0f1d14', alignItems: 'center', justifyContent: 'center' },
  img: { width: '100%', height: '100%' },
  badges: { position: 'absolute', top: 8, left: 8, gap: 4 },
  b: { color: '#fff', fontSize: 10, fontWeight: '800', paddingHorizontal: 8, paddingVertical: 3, borderRadius: 10, overflow: 'hidden', alignSelf: 'flex-start' },
  name: { fontSize: 14.5, fontWeight: '700', color: '#fff' },
  cat: { fontSize: 11, color: AMBER, fontWeight: '700' },
  meta: { fontSize: 11.5, color: MUTED },
  price: { fontSize: 16, fontWeight: '800', color: '#5BFF9E', marginTop: 3 },
  per: { fontSize: 11, color: MUTED, fontWeight: '500' },
  add: { margin: 10, marginTop: 2, backgroundColor: GREEN, borderRadius: 10, paddingVertical: 9, alignItems: 'center' },
  addT: { color: INK, fontWeight: '800', fontSize: 14 },
  empty: { textAlign: 'center', color: MUTED, marginTop: 40 },
  err: { color: '#ff6b6b', margin: 8 },
});
