import React, { useCallback, useEffect, useState } from 'react';
import { ActivityIndicator, FlatList, RefreshControl, StyleSheet, View } from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';
import { getLiveBoard, LiveRow } from '../api';
import { BG, BORDER, CARD, GREEN, MUTED } from '../config';
import { Text, ugx } from '../ui';

export default function PricesScreen() {
  const [rows, setRows] = useState<LiveRow[]>([]);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [err, setErr] = useState('');
  const load = useCallback(async () => {
    try { setErr(''); const j = await getLiveBoard(); setRows(j.rows || []); } catch (e: any) { setErr('Prices are unavailable right now.'); }
    setLoading(false); setRefreshing(false);
  }, []);
  useEffect(() => { load(); const t = setInterval(load, 15000); return () => clearInterval(t); }, [load]);
  return (
    <SafeAreaView style={{ flex: 1, backgroundColor: BG }} edges={['top']}>
      <View style={{ paddingHorizontal: 16, paddingTop: 12, paddingBottom: 8 }}>
        <Text style={s.h}>📊 Market Prices</Text>
        <Text style={s.sub}>Live asking prices from farmers on AgriBridge (UGX per kg)</Text>
      </View>
      {loading ? <ActivityIndicator style={{ marginTop: 40 }} size="large" color={GREEN} /> : (
        <FlatList
          data={rows}
          keyExtractor={(r) => r.crop}
          contentContainerStyle={{ padding: 16, paddingTop: 4 }}
          refreshControl={<RefreshControl refreshing={refreshing} tintColor={GREEN} onRefresh={() => { setRefreshing(true); load(); }} />}
          ListHeaderComponent={err ? <Text style={{ color: '#ff6b6b', marginBottom: 8 }}>{err}</Text> : undefined}
          ListEmptyComponent={<Text style={{ color: MUTED, textAlign: 'center', marginTop: 40 }}>No prices yet.</Text>}
          renderItem={({ item }) => {
            const up = (item.change_pct ?? 0) > 0, down = (item.change_pct ?? 0) < 0;
            return (
              <View style={s.card}>
                <View style={{ flex: 1 }}>
                  <Text style={s.name}>{item.crop}</Text>
                  <Text style={s.meta}>{item.sellers ? item.sellers + ' seller' + (item.sellers > 1 ? 's' : '') : 'Reference price'}{item.low && item.high && item.low !== item.high ? ` · ${ugx(item.low)} – ${ugx(item.high)}` : ''}</Text>
                </View>
                <View style={{ alignItems: 'flex-end' }}>
                  <Text style={s.price}>{ugx(item.avg ?? item.ref_price ?? 0)}</Text>
                  {item.change_pct != null ? <Text style={{ color: up ? GREEN : down ? '#ff6b6b' : MUTED, fontWeight: '700', fontSize: 12 }}>{up ? '▲' : down ? '▼' : '•'} {Math.abs(item.change_pct)}%</Text> : null}
                </View>
              </View>
            );
          }}
        />
      )}
    </SafeAreaView>
  );
}
const s = StyleSheet.create({
  h: { fontSize: 22, fontWeight: '800', color: '#fff' },
  sub: { fontSize: 12.5, color: MUTED, marginTop: 2 },
  card: { flexDirection: 'row', alignItems: 'center', backgroundColor: CARD, borderWidth: 1, borderColor: BORDER, borderRadius: 14, padding: 14, marginBottom: 10 },
  name: { fontSize: 16, fontWeight: '800', color: '#fff' },
  meta: { fontSize: 12, color: MUTED, marginTop: 2 },
  price: { fontSize: 16, fontWeight: '800', color: '#5BFF9E' },
});
