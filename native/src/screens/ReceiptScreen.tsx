import React, { useEffect, useState } from 'react';
import { ActivityIndicator, ScrollView, StyleSheet, View } from 'react-native';
import { Text } from '../ui';
import { receipt } from '../api';
import { Center, ugx } from '../ui';

const label = (k: string) => k.replace(/_/g, ' ').replace(/^./, (c) => c.toUpperCase());

export default function ReceiptScreen({ route }: any) {
  const [r, setR] = useState<any>(null);
  const [err, setErr] = useState('');
  useEffect(() => { receipt(route.params.orderId).then(setR).catch((e) => setErr(e.message)); }, [route.params.orderId]);
  if (err) return <Center><Text style={{ color: '#ff6b6b' }}>{err}</Text></Center>;
  if (!r) return <Center><ActivityIndicator size="large" color="#0B3D1E" /></Center>;
  const o = r.order || r;
  const money = /price|amount|total|fee/i;
  const rows = Object.entries(o).filter(([, v]) => v !== null && v !== '' && typeof v !== 'object' && !/(_id$|^id$|token|secret)/i.test(String(v)));
  const items: any[] = Array.isArray(r.items) ? r.items : [];
  return (
    <ScrollView style={{ backgroundColor: '#050B08' }} contentContainerStyle={{ padding: 16 }}>
      <View style={s.card}>
        <Text style={s.h}>Receipt</Text>
        {rows.filter(([k]) => !/_id$|^id$|^buyer|^farmer|updated_at/.test(k)).map(([k, v]) => (
          <Text key={k} style={s.row}><Text style={{ fontWeight: '700' }}>{label(k)}: </Text>{money.test(k) && !isNaN(Number(v)) ? ugx(Number(v)) : String(v)}</Text>
        ))}
        {items.map((i, n) => (
          <Text key={n} style={s.row}>• {i.product || i.name} × {i.quantity} — {ugx((i.price_per_unit ?? i.unit_price ?? 0) * (i.quantity ?? 1))}</Text>
        ))}
      </View>
    </ScrollView>
  );
}
const s = StyleSheet.create({ card: { backgroundColor: '#0e1a13', borderRadius: 14, padding: 16 }, h: { fontSize: 20, fontWeight: '800', marginBottom: 8 }, row: { marginTop: 4, fontSize: 15 } });
