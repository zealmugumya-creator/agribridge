import React, { useCallback, useState } from 'react';
import { ActivityIndicator, FlatList, RefreshControl, StyleSheet, View } from 'react-native';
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
  const load = useCallback(async () => {
    try { setErr(''); setOrders(await getMyOrders()); } catch (e: any) { setErr(e.message); setOrders((o) => o ?? []); }
    setRefreshing(false);
  }, []);
  useFocusEffect(useCallback(() => { load(); }, [load]));

  if (!orders) return <Center><ActivityIndicator size="large" color="#0B3D1E" /></Center>;
  return (
    <FlatList
      style={{ backgroundColor: '#050B08' }}
      contentContainerStyle={{ padding: 12 }}
      data={orders}
      keyExtractor={(o) => o.id}
      refreshControl={<RefreshControl refreshing={refreshing} onRefresh={() => { setRefreshing(true); load(); }} />}
      ListHeaderComponent={err ? <Text style={{ color: '#ff6b6b' }}>{err}</Text> : undefined}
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
  card: { backgroundColor: '#0e1a13', borderRadius: 12, padding: 14, marginBottom: 10 },
  name: { fontWeight: '700', fontSize: 16 },
  meta: { color: '#8FA79A', marginTop: 3 },
  act: { color: '#17E06B', fontWeight: '700', paddingVertical: 4 },
});
