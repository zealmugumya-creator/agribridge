import React, { useCallback, useEffect, useState } from 'react';
import { ActivityIndicator, FlatList, Image, Pressable, RefreshControl, StyleSheet, Text, TextInput, View } from 'react-native';
import { getListings, Listing } from '../api';
import { ugx } from '../ui';
import { DARK } from '../config';
import { useI18n } from '../i18n';

export default function HomeScreen({ navigation }: any) {
  const { t } = useI18n();
  const [items, setItems] = useState<Listing[]>([]);
  const [q, setQ] = useState('');
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [err, setErr] = useState('');

  const load = useCallback(async () => {
    try { setErr(''); setItems(await getListings()); } catch (e: any) { setErr(e.message); }
    setLoading(false); setRefreshing(false);
  }, []);
  useEffect(() => { load(); }, [load]);

  const shown = q.trim() ? items.filter((l) => (l.crop_name || '').toLowerCase().includes(q.trim().toLowerCase())) : items;

  if (loading) return <View style={s.c}><ActivityIndicator size="large" color={DARK} /></View>;
  return (
    <View style={{ flex: 1, backgroundColor: '#F4FAF5' }}>
      <TextInput style={s.search} placeholder={t('search')} value={q} onChangeText={setQ} />
      {!!err && <Text style={s.err}>{err} — pull down to retry</Text>}
      <FlatList
        data={shown}
        keyExtractor={(l) => l.id}
        contentContainerStyle={{ padding: 12 }}
        refreshControl={<RefreshControl refreshing={refreshing} onRefresh={() => { setRefreshing(true); load(); }} />}
        ListEmptyComponent={<Text style={s.empty}>No produce found.</Text>}
        renderItem={({ item }) => (
          <Pressable style={s.card} onPress={() => navigation.navigate('Detail', { listing: item })}>
            {item.image_url?.startsWith('http') ? <Image source={{ uri: item.image_url }} style={s.img} /> : <View style={[s.img, { backgroundColor: '#dcebdf' }]} />}
            <View style={{ flex: 1, padding: 10 }}>
              <Text style={s.name}>{item.crop_name}</Text>
              <Text style={s.meta}>{item.farmers?.full_name || item.farmer_name || 'Local farmer'}{item.district ? ' · ' + item.district : ''}</Text>
              <Text style={s.price}>{ugx(item.price_per_kg)} / {item.unit || item.sale_unit || 'kg'}</Text>
            </View>
          </Pressable>
        )}
      />
    </View>
  );
}

const s = StyleSheet.create({
  c: { flex: 1, alignItems: 'center', justifyContent: 'center' },
  search: { margin: 12, backgroundColor: '#fff', borderRadius: 12, borderWidth: 1, borderColor: '#cfe3d4', padding: 12, fontSize: 16 },
  err: { color: '#b3261e', marginHorizontal: 16 },
  empty: { textAlign: 'center', color: '#667', marginTop: 40 },
  card: { flexDirection: 'row', backgroundColor: '#fff', borderRadius: 14, marginBottom: 12, overflow: 'hidden', elevation: 1 },
  img: { width: 96, height: 96 },
  name: { fontSize: 17, fontWeight: '700', color: DARK },
  meta: { color: '#667', marginTop: 2 },
  price: { marginTop: 6, fontWeight: '700', color: '#1B7F3B' },
});
