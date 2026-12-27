import React, { useCallback, useState } from 'react';
import { ActivityIndicator, Alert, FlatList, StyleSheet, View } from 'react-native';
import { Text } from '../ui';
import { useFocusEffect } from '@react-navigation/native';
import { farmerOrders, setOrderStatus } from '../api';
import { Center, ugx } from '../ui';

const NEXT: Record<string, [string, 'confirmed' | 'in_transit' | 'delivered'] | undefined> = {
  pending: ['Confirm order', 'confirmed'],
  confirmed: ['Mark in transit', 'in_transit'],
  in_transit: ['Mark delivered', 'delivered'],
};

export default function ReceivedScreen() {
  const [rows, setRows] = useState<any[] | null>(null);
  const [err, setErr] = useState('');
  const load = useCallback(async () => {
    try { setErr(''); setRows(await farmerOrders()); } catch (e: any) { setErr(e.message); setRows((r) => r ?? []); }
  }, []);
  useFocusEffect(useCallback(() => { load(); }, [load]));

  const move = async (id: string, st: 'confirmed' | 'in_transit' | 'delivered' | 'cancelled') => {
    try { await setOrderStatus(id, st); load(); } catch (e: any) { Alert.alert('Could not update', e.message); }
  };

  if (!rows) return <Center><ActivityIndicator size="large" color="#0B3D1E" /></Center>;
  return (
    <FlatList
      style={{ backgroundColor: '#050B08' }}
      contentContainerStyle={{ padding: 12 }}
      data={rows}
      keyExtractor={(o) => o.id}
      ListHeaderComponent={err ? <Text style={{ color: '#ff6b6b' }}>{err}</Text> : undefined}
      ListEmptyComponent={<Text style={{ textAlign: 'center', color: '#8FA79A', marginTop: 40 }}>No orders yet.</Text>}
      renderItem={({ item }) => {
        const nx = NEXT[item.status || 'pending'];
        return (
          <View style={s.card}>
            <Text style={s.name}>{item.product || 'Order'} {item.quantity ? '× ' + item.quantity : ''}</Text>
            <Text style={s.meta}>Status: {item.status} · Payment: {item.payment_status || 'pending'}</Text>
            <Text style={s.meta}>{ugx(item.total_price ?? item.total_amount ?? 0)}{item.delivery_address ? ' · ' + item.delivery_address : ''}</Text>
            <View style={s.row}>
              {nx && <Text style={s.act} onPress={() => move(item.id, nx[1])}>{nx[0]}</Text>}
              {(item.status === 'pending' || item.status === 'confirmed') && (
                <Text style={[s.act, { color: '#ff6b6b' }]} onPress={() => Alert.alert('Cancel this order?', 'This cannot be undone.', [{ text: 'No' }, { text: 'Cancel order', style: 'destructive', onPress: () => move(item.id, 'cancelled') }])}>Cancel</Text>
              )}
            </View>
          </View>
        );
      }}
    />
  );
}
const s = StyleSheet.create({
  card: { backgroundColor: '#0e1a13', borderRadius: 12, padding: 14, marginBottom: 10 },
  name: { fontWeight: '700', fontSize: 16 },
  meta: { color: '#8FA79A', marginTop: 3 },
  row: { flexDirection: 'row', gap: 18, marginTop: 10 },
  act: { color: '#17E06B', fontWeight: '700', paddingVertical: 4 },
});
