import React, { useCallback, useState } from 'react';
import { ActivityIndicator, FlatList, Pressable, RefreshControl, ScrollView, StyleSheet, View } from 'react-native';
import { Text } from '../ui';
import { useFocusEffect } from '@react-navigation/native';
import { getMyOrders, Order } from '../api';
import { Center, ugx } from '../ui';
import { useI18n } from '../i18n';

export default function OrdersScreen({ navigation }: any) {
  const { t } = useI18n();
  const [orders, setOrders] = useState<Order[] | null>(null);
  const [err, setErr] = useState('');
  const [refreshing, setRefreshing] = useState(false);
  const [tab, setTab] = useState('all');
  const load = useCallback(async () => {
    try { setErr(''); setOrders(await getMyOrders()); } catch (e: any) { setErr(e.message); setOrders((o) => o ?? []); }
    setRefreshing(false);
  }, []);
  useFocusEffect(useCallback(() => { load(); }, [load]));

  if (!orders) return <Center><ActivityIndicator size="large" color="#0B3D1E" /></Center>;
  return (
    <FlatList
      style={{ backgroundColor: '#050B08' }}
      contentContainerStyle={{ paddingBottom: 150 }}
      data={orders.filter((o) => tab === 'all' || (tab === 'processing' ? o.status === 'confirmed' : tab === 'shipped' ? o.status === 'in_transit' : (o.status || 'pending') === tab))}
      keyExtractor={(o) => o.id}
      refreshControl={<RefreshControl refreshing={refreshing} onRefresh={() => { setRefreshing(true); load(); }} />}
      ListHeaderComponent={<View>
        <View style={{ padding: 18, paddingTop: 26, backgroundColor: '#07170e', borderBottomWidth: 1, borderBottomColor: '#1c3a28' }}>
          <Text style={{ fontSize: 30, fontWeight: '800', color: '#fff' }}>📦 My Orders</Text>
          <Text style={{ color: '#8FA79A', fontSize: 17, marginTop: 6 }}>Track and manage your purchases</Text>
        </View>
        <ScrollView horizontal showsHorizontalScrollIndicator={false} style={{ borderBottomWidth: 1, borderBottomColor: '#1c3a28', marginBottom: 12 }}>
          {[['all', 'All'], ['pending', 'Pending'], ['processing', 'Processing'], ['shipped', 'Shipped'], ['delivered', 'Delivered']].map(([k, l]) => (
            <Pressable key={k} onPress={() => setTab(k)} style={[{ paddingHorizontal: 20, paddingVertical: 18 }, tab === k && { borderBottomWidth: 2, borderBottomColor: '#17E06B' }]}>
              <Text style={{ fontSize: 17, fontWeight: '700', color: tab === k ? '#17E06B' : '#8FA79A' }}>{l}</Text>
            </Pressable>
          ))}
        </ScrollView>
        {err ? <Text style={{ color: '#ff6b6b', paddingHorizontal: 16 }}>{err}</Text> : null}
      </View>}
      ListEmptyComponent={<Text style={{ textAlign: 'center', color: '#8FA79A', marginTop: 40 }}>{t('noOrders')}</Text>}
      renderItem={({ item }) => (
        <View style={s.card}>
          <Text style={s.name}>{item.product || 'Order'} {item.quantity ? '× ' + item.quantity : ''}</Text>
          <Text style={s.meta}>Status: {item.status || 'pending'} · Payment: {item.payment_status || 'pending'}</Text>
          <Text style={s.meta}>{ugx(item.total_price ?? item.total_amount ?? 0)}{item.tracking_code ? ' · Track ' + item.tracking_code : ''}</Text>
          <View style={{ flexDirection: 'row', gap: 18, marginTop: 8 }}>
            <Text style={s.act} onPress={() => navigation.navigate('Track', { code: item.tracking_code || item.order_ref || '' })}>{t('track')}</Text>
            <Text style={s.act} onPress={() => navigation.navigate('Receipt', { orderId: item.id })}>{t('receipt')}</Text>
            {canPayAgain(item) && (
              <Text style={s.act} onPress={() => navigation.navigate('PayRetry', { orderRef: item.payment_ref || item.order_ref, amount: item.total_price ?? item.total_amount ?? 0 })}>Pay now</Text>
            )}
          </View>
        </View>
      )}
    />
  );
}

// An order can be paid again while it is unpaid, still open, and has a reference to pay against.
function canPayAgain(o: Order): boolean {
  const pay = String(o.payment_status || 'pending').toLowerCase();
  const st = String(o.status || 'pending').toLowerCase();
  return pay !== 'paid' && pay !== 'refunded' && st !== 'cancelled' && st !== 'delivered' && !!(o.payment_ref || o.order_ref);
}

const s = StyleSheet.create({
  card: { backgroundColor: '#0c150f', borderWidth: 1, borderColor: '#1c3a28', borderRadius: 20, padding: 16, marginBottom: 12, marginHorizontal: 16 },
  name: { fontWeight: '700', fontSize: 16 },
  meta: { color: '#8FA79A', marginTop: 3 },
  act: { color: '#17E06B', fontWeight: '700', paddingVertical: 4 },
});
