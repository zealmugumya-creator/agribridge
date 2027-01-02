import React, { useCallback, useEffect, useState } from 'react';
import { ActivityIndicator, RefreshControl, ScrollView, StyleSheet, View } from 'react-native';
import { getLiveBoard, LiveRow } from '../api';
import { BG, BORDER, GREEN, MUTED } from '../config';
import { HEAD, Text } from '../ui';

const EMO: Record<string, string> = { avocado: '🥑', beans: '🫘', banana: '🍌', bananas: '🍌', cabbage: '🥬', cassava: '🥔', coffee: '☕', maize: '🌽', tomato: '🍅', tomatoes: '🍅', onion: '🧅', onions: '🧅', potato: '🥔', rice: '🍚', carrot: '🥕', carrots: '🥕', mango: '🥭', pineapple: '🍍', cattle: '🐄', goat: '🐐', goats: '🐐', chicken: '🐔', fish: '🐟', honey: '🍯', barley: '🌾', groundnuts: '🥜' };
const emo = (c: string) => { const k = c.toLowerCase(); const hit = Object.keys(EMO).find((e) => k.includes(e)); return hit ? EMO[hit] : '🌱'; };
const n = (v: number | null | undefined) => (v == null ? '—' : Math.round(v).toLocaleString('en-US'));
const W = [150, 120, 130, 90, 120, 80];

export default function PricesScreen() {
  const [rows, setRows] = useState<LiveRow[]>([]);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [err, setErr] = useState('');
  const [at, setAt] = useState(new Date());
  const load = useCallback(async () => {
    try { setErr(''); const j = await getLiveBoard(); setRows(j.rows || []); setAt(new Date()); } catch { setErr('Prices are unavailable right now.'); }
    setLoading(false); setRefreshing(false);
  }, []);
  useEffect(() => { load(); const t = setInterval(load, 15000); return () => clearInterval(t); }, [load]);
  const head = ['CROP', "FARMERS' PRICE (UGX/KG)", 'LOW – HIGH', 'SELLERS', 'MARKET REF.', 'CHANGE'];
  return (
    <ScrollView style={{ flex: 1, backgroundColor: BG }} contentContainerStyle={{ paddingBottom: 150 }} refreshControl={<RefreshControl refreshing={refreshing} tintColor={GREEN} onRefresh={() => { setRefreshing(true); load(); }} />}>
      <View style={{ padding: 18, paddingTop: 26, backgroundColor: '#07170e', borderBottomWidth: 1, borderBottomColor: BORDER }}>
        <Text style={{ fontFamily: HEAD, fontSize: 24, color: '#fff' }}>📊 Market Prices</Text>
        <Text style={{ color: MUTED, fontSize: 16, marginTop: 8, lineHeight: 24 }}>What farmers are asking on AgriBridge, right now, next to market reference prices · <Text style={{ color: GREEN, fontWeight: '700' }}>● Live · {at.toLocaleTimeString('en-GB')}</Text></Text>
      </View>
      {err ? <Text style={{ color: '#ff6b6b', margin: 16 }}>{err}</Text> : null}
      {loading ? <ActivityIndicator style={{ marginTop: 40 }} size="large" color={GREEN} /> : (
        <ScrollView horizontal showsHorizontalScrollIndicator={false} style={s.table} contentContainerStyle={{ flexGrow: 1 }}>
          <View>
            <View style={[s.tr, { borderBottomWidth: 1, borderBottomColor: BORDER }]}>
              {head.map((h, i) => <Text key={h} style={[s.th, { width: W[i] }]}>{h}</Text>)}
            </View>
            {rows.length === 0 ? <Text style={{ color: MUTED, padding: 20 }}>No prices yet.</Text> : rows.map((r) => {
              const ch = r.change_pct;
              return (
                <View key={r.crop} style={[s.tr, { borderBottomWidth: 1, borderBottomColor: BORDER + '88' }]}>
                  <Text style={[s.td, { width: W[0], fontWeight: '700' }]}>{emo(r.crop)} {r.crop}</Text>
                  <Text style={[s.td, { width: W[1], fontWeight: '800', fontSize: 18 }]}>{n(r.avg)}</Text>
                  <Text style={[s.td, { width: W[2] }]}>{n(r.low)} – {n(r.high)}</Text>
                  <Text style={[s.td, { width: W[3] }]}>{r.sellers || 'none yet'}</Text>
                  <Text style={[s.td, { width: W[4] }]}>{n(r.ref_price)}</Text>
                  <Text style={[s.td, { width: W[5], color: ch ? (ch > 0 ? GREEN : '#ff6b6b') : MUTED, fontWeight: '700' }]}>{ch == null || ch === 0 ? '—' : `${ch > 0 ? '▲' : '▼'} ${Math.abs(ch)}%`}</Text>
                </View>
              );
            })}
          </View>
        </ScrollView>
      )}
    </ScrollView>
  );
}
const s = StyleSheet.create({
  table: { margin: 16, borderWidth: 1, borderColor: BORDER, borderRadius: 24, backgroundColor: '#0a120d' },
  tr: { flexDirection: 'row', alignItems: 'center', paddingVertical: 12 },
  th: { color: MUTED, fontWeight: '800', fontSize: 13, letterSpacing: 0.6, paddingHorizontal: 14 },
  td: { fontSize: 16, color: '#fff', paddingHorizontal: 14 },
});
