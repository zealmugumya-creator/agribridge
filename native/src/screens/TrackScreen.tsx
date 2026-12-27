import React, { useState } from 'react';
import { Alert, ScrollView, StyleSheet, View } from 'react-native';
import { Text, TextInput } from '../ui';
import { track } from '../api';
import { Button } from '../ui';

export default function TrackScreen({ route }: any) {
  const [code, setCode] = useState<string>(route.params?.code || '');
  const [res, setRes] = useState<any>(null);
  const [busy, setBusy] = useState(false);
  const go = async () => {
    if (code.trim().length < 4) return Alert.alert('Tracking', 'Enter your tracking code (TRK-…) or order reference (AB-…).');
    setBusy(true); setRes(null);
    try { setRes(await track(code)); } catch (e: any) { Alert.alert('Not found', e.message); }
    setBusy(false);
  };
  const Row = ({ k, v }: { k: string; v?: string }) => (v ? <Text style={s.row}><Text style={{ fontWeight: '700' }}>{k}: </Text>{v}</Text> : null);
  return (
    <ScrollView style={{ backgroundColor: '#050B08' }} contentContainerStyle={{ padding: 20 }} keyboardShouldPersistTaps="handled">
      <TextInput style={s.in} placeholder="TRK-… or AB-…" autoCapitalize="characters" value={code} onChangeText={setCode} />
      <Button title="Track" busy={busy} onPress={go} />
      {res?.ok && (
        <View style={s.card}>
          <Text style={s.status}>{String(res.status).replace(/_/g, ' ').toUpperCase()}</Text>
          <Row k="Order" v={res.order_ref} />
          <Row k="From" v={res.pickup_location} />
          <Row k="To" v={res.delivery_location} />
          <Row k="Driver" v={res.driver_name} />
          <Row k="Vehicle" v={res.vehicle} />
          <Row k="Expected" v={res.estimated_arrival ? new Date(res.estimated_arrival).toLocaleString() : ''} />
          {!res.rider_assigned && <Text style={{ color: '#8FA79A', marginTop: 8 }}>A rider has not been assigned yet.</Text>}
        </View>
      )}
    </ScrollView>
  );
}
const s = StyleSheet.create({
  in: { backgroundColor: '#0e1a13', borderRadius: 12, borderWidth: 1, borderColor: '#1c3a28', padding: 14, fontSize: 16, marginBottom: 12 },
  card: { backgroundColor: '#0e1a13', borderRadius: 14, padding: 16, marginTop: 18 },
  status: { fontSize: 20, fontWeight: '800', color: '#17E06B', marginBottom: 8 },
  row: { marginTop: 4, fontSize: 15 },
});
