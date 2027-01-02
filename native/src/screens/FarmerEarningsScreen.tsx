import React from 'react';
import { ActivityIndicator, ScrollView, View } from 'react-native';
import { useFocusEffect } from '@react-navigation/native';
import { myPayouts } from '../api';
import { BG, GREEN } from '../config';
import { Card, Empty, Note, RefreshLink, SecHead, Stat, Stats, Title, bucket, count, net, ugx0 } from '../farmKit';
import { Text } from '../ui';

export default function FarmerEarningsScreen({ navigation }: any) {
  const [P, setP] = React.useState<any[] | null>(null);
  const [err, setErr] = React.useState('');
  const load = React.useCallback(() => { setErr(''); myPayouts().then(setP).catch((e) => { setErr(e.message); setP([]); }); }, []);
  useFocusEffect(load);
  if (!P) return <View style={{ flex: 1, backgroundColor: BG, justifyContent: 'center' }}><ActivityIndicator color={GREEN} size="large" /></View>;
  const sum = (f: string) => P.reduce((a, p) => a + Number(p[f] || 0), 0);
  const paidRows = P.filter((p) => bucket(p) === 'paid');
  return (
    <ScrollView style={{ flex: 1, backgroundColor: BG }} contentContainerStyle={{ padding: 16, paddingBottom: 140 }}>
      <Title>Earnings</Title>
      {err ? <Text style={{ color: '#ff6b6b', marginBottom: 10 }}>{err}</Text> : null}
      <Stats>
        <Stat label="Awaiting payout" value={ugx0(net(P, 'pending'))} sub={`${count(P, 'pending')} records`} />
        <Stat label="Paid out" value={ugx0(net(P, 'paid'))} sub={`${count(P, 'paid')} records`} />
        <Stat label="Completed sales" value={String(paidRows.length)} sub="delivered & paid orders" />
        <Stat label="Order value" value={ugx0(sum('gross_amount'))} sub="before commission" />
      </Stats>
      <SecHead title="Commission" />
      <Card><Text style={{ fontSize: 20, fontWeight: '800' }}>{ugx0(sum('commission_amount'))}</Text>
        <Text style={{ color: '#8FA79A', marginTop: 4, lineHeight: 21 }}>Deducted from {ugx0(sum('gross_amount'))} of completed order value across {P.length} payout record(s). Each payout stores its own rate.</Text></Card>
      {P.length === 0 ? (
        <Empty ic="💰" title="No payout record yet" body="AgriBridge creates one payout record per order after it is delivered and the buyer payment is recorded. Delivered orders without a payout are still awaiting payment." cta="See your orders" onCta={() => navigation.navigate('Received')} />
      ) : P.slice(0, 30).map((p) => (
        <Card key={p.id}>
          <Text style={{ fontWeight: '800', fontSize: 16 }}>{ugx0(Number(p.net_amount || 0))} <Text style={{ color: '#8FA79A', fontSize: 12 }}>· {bucket(p)}</Text></Text>
          <Text style={{ color: '#8FA79A', marginTop: 4 }}>Order value {ugx0(Number(p.gross_amount || 0))} · commission {ugx0(Number(p.commission_amount || 0))}</Text>
          <Text style={{ color: '#8FA79A', fontSize: 12, marginTop: 2 }}>{p.created_at ? new Date(p.created_at).toLocaleDateString() : ''}</Text>
        </Card>
      ))}
      <Note>These are the server's own payout records — nothing here is estimated. Delivery and transport charges are not included: an order does not store a delivery fee, so it cannot be reported as money. Payment method and buyer payment status live under Orders.</Note>
      <RefreshLink onPress={load} />
    </ScrollView>
  );
}
