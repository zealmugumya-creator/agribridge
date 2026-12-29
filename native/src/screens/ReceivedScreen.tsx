import React from 'react';
import { ActivityIndicator, Alert, Pressable, ScrollView, StyleSheet, View } from 'react-native';
import { useFocusEffect } from '@react-navigation/native';
import { farmerOrders, setOrderStatus } from '../api';
import { BG, BORDER, GREEN, INK, MUTED } from '../config';
import { Card, Chips, Empty, Note, Title, ugx0 } from '../farmKit';
import { Text } from '../ui';

const NEXT: Record<string, [string, 'confirmed' | 'in_transit' | 'delivered'] | undefined> = {
  pending: ['Confirm order', 'confirmed'], confirmed: ['Mark in transit', 'in_transit'], in_transit: ['Mark delivered', 'delivered'],
};
const IN = (o: any, k: string) => { const st = o.status || 'pending'; return k === 'all' ? true : k === 'open' ? !!NEXT[st] : k === 'moving' ? st === 'in_transit' : k === 'done' ? st === 'delivered' : st === k; };
const TABS: [string, string][] = [['open', 'Needs action'], ['pending', 'New'], ['confirmed', 'Confirmed'], ['moving', 'On the way'], ['done', 'Delivered'], ['all', 'All']];

export default function ReceivedScreen({ navigation }: any) {
  const [rows, setRows] = React.useState<any[] | null>(null);
  const [f, setF] = React.useState('open');
  const [err, setErr] = React.useState('');
  const load = React.useCallback(async () => { try { setErr(''); setRows(await farmerOrders()); } catch (e: any) { setErr(e.message); setRows((r) => r ?? []); } }, []);
  useFocusEffect(React.useCallback(() => { load(); }, [load]));
  const move = async (id: string, st: 'confirmed' | 'in_transit' | 'delivered' | 'cancelled') => { try { await setOrderStatus(id, st); load(); } catch (e: any) { Alert.alert('Could not update', e.message); } };
  if (!rows) return <View style={{ flex: 1, backgroundColor: BG, justifyContent: 'center' }}><ActivityIndicator color={GREEN} size="large" /></View>;
  const shown = rows.filter((o) => IN(o, f));
  return (
    <ScrollView style={{ flex: 1, backgroundColor: BG }} contentContainerStyle={{ padding: 16, paddingBottom: 140 }}>
      <Title>Orders</Title>
      {err ? <Text style={{ color: '#ff6b6b', marginBottom: 10 }}>{err}</Text> : null}
      <Chips value={f} onChange={setF} items={TABS.map(([k, l]) => ({ k, label: `${l} (${rows.filter((o) => IN(o, k)).length})` }))} />
      {shown.length === 0 ? (
        rows.length ? <Empty ic="📭" title="No orders in this tab" body="Switch tabs to see the rest of your orders." cta="Show all" onCta={() => setF('all')} />
          : <Empty ic="📥" title="No orders yet" body="Buyers order the produce you list. Your listings are what make this happen." cta="Sell produce" onCta={() => navigation.navigate('AddListing')} />
      ) : shown.map((o) => {
        const nx = NEXT[o.status || 'pending'];
        return (
          <Card key={o.id}>
            <Text style={{ fontSize: 18, fontWeight: '800' }}>{o.product || 'Order'} {o.quantity ? '× ' + o.quantity : ''}</Text>
            <Text style={{ color: MUTED, marginTop: 4 }}>Status: {o.status || 'pending'} · Payment: {o.payment_status || 'pending'}</Text>
            <Text style={{ color: GREEN, fontWeight: '800', marginTop: 4 }}>{ugx0(Number(o.total_price ?? o.total_amount ?? 0))}</Text>
            {o.delivery_address ? <Text style={{ color: MUTED, marginTop: 2 }}>📍 {o.delivery_address}</Text> : null}
            <View style={{ flexDirection: 'row', gap: 10, marginTop: 12, flexWrap: 'wrap' }}>
              {nx && <Pressable style={s.go} onPress={() => move(o.id, nx[1])}><Text style={{ color: INK, fontWeight: '800' }}>{nx[0]}</Text></Pressable>}
              {(o.status === 'pending' || o.status === 'confirmed') && <Pressable style={s.no} onPress={() => Alert.alert('Cancel this order?', 'The buyer is told and the reserved quantity goes back to your listing. This cannot be undone.', [{ text: 'No' }, { text: 'Cancel order', style: 'destructive', onPress: () => move(o.id, 'cancelled') }])}><Text style={{ color: '#ff6b6b', fontWeight: '700' }}>Cancel</Text></Pressable>}
            </View>
          </Card>
        );
      })}
      <Note>Confirming, cancelling or marking an order moves it through the same server-side rules the AgriBridge team uses, so stock stays correct. Cancelling returns the reserved quantity to your listing and cannot be undone from this screen.</Note>
      <Text style={{ color: GREEN, fontWeight: '800', fontSize: 19, marginTop: 20 }} onPress={() => navigation.navigate('Track')}>Delivery & tracking ›</Text>
    </ScrollView>
  );
}
const s = StyleSheet.create({
  go: { backgroundColor: '#25e87b', borderRadius: 12, paddingHorizontal: 18, paddingVertical: 12 },
  no: { borderWidth: 1, borderColor: '#ff6b6b66', borderRadius: 12, paddingHorizontal: 18, paddingVertical: 12 },
});
