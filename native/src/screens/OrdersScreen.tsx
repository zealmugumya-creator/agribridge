import React, { useCallback, useState } from 'react';
import { ActivityIndicator, FlatList, RefreshControl, StyleSheet, Text, View } from 'react-native';
import { useFocusEffect } from '@react-navigation/native';
import { getMyOrders, Order } from '../api';
import { Center, ugx } from '../ui';

export default function OrdersScreen() {
  const [orders, setOrders] = useState<Order[] | null>(null);
  const [err, setErr] = useState('');
  const [refreshing, setRefreshing] = useState(false);
  const load = useCallback(async () => {
    try { setErr(''); setOrders(await getMyOrders()); } catch (e: any) { setErr(e.message); setOrders((o) => o ?? []); }
    setRefreshing(false);
  }, []);
  useFocusEffect(useCallback(() => { load(); }, [load]));

  if (!orders) return <Center><ActivityIndicator size="large" color="#0B3D1E" /></Center>;
  return (
    <FlatList
      style={{ backgroundColor: '#F4FAF5' }}
      contentContainerStyle={{ padding: 12 }}
      data={orders}
      keyExtractor={(o) => o.id}
      refreshControl={<RefreshControl refreshing={refreshing} onRefresh={() => { setRefreshing(true); load(); }} />}
      ListHeaderComponent={err ? <Text style={{ color: '#b3261e' }}>{err}</Text> : undefined}
      ListEmptyComponent={<Text style={{ textAlign: 'center', color: '#667', marginTop: 40 }}>No orders yet.</Text>}
      renderItem={({ item }) => (
        <View style={s.card}>
          <Text style={s.name}>{item.product || 'Order'} {item.quantity ? '× ' + item.quantity : ''}</Text>
          <Text style={s.meta}>Status: {item.status || 'pending'} · Payment: {item.payment_status || 'pending'}</Text>
          <Text style={s.meta}>{ugx(item.total_price ?? item.total_amount ?? 0)}{item.tracking_code ? ' · Track ' + item.tracking_code : ''}</Text>
        </View>
      )}
    />
  );
}

const s = StyleSheet.create({
  card: { backgroundColor: '#fff', borderRadius: 12, padding: 14, marginBottom: 10 },
  name: { fontWeight: '700', fontSize: 16 },
  meta: { color: '#667', marginTop: 3 },
});
