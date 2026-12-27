import React, { useCallback, useState } from 'react';
import { ActivityIndicator, Alert, FlatList, Linking, StyleSheet, View } from 'react-native';
import { Text, TextInput } from '../ui';
import * as Location from 'expo-location';
import { useFocusEffect } from '@react-navigation/native';
import { tpAdvance, tpDeliveries, tpLocation, tpProof } from '../api';
import { pickPhoto } from '../photo';
import { Button, Center, ugx } from '../ui';

const LABEL: Record<string, string> = { picked_up: 'Mark picked up', in_transit: 'Start trip', at_checkpoint: 'At checkpoint' };

export default function MyDeliveriesScreen() {
  const [rows, setRows] = useState<any[] | null>(null);
  const [err, setErr] = useState('');
  const [codes, setCodes] = useState<Record<string, string>>({});
  const load = useCallback(async () => {
    try { setErr(''); setRows((await tpDeliveries()).deliveries || []); } catch (e: any) { setErr(e.message); setRows((r) => r ?? []); }
  }, []);
  useFocusEffect(useCallback(() => { load(); }, [load]));

  const advance = async (id: string, st: string) => { try { await tpAdvance(id, st); load(); } catch (e: any) { Alert.alert('Could not update', e.message); load(); } };
  const share = async () => {
    try {
      const p = await Location.requestForegroundPermissionsAsync();
      if (!p.granted) return Alert.alert('Location', 'Allow location so the buyer can follow the delivery.');
      const pos = await Location.getCurrentPositionAsync({});
      await tpLocation(pos.coords.latitude, pos.coords.longitude);
      Alert.alert('Location sent');
    } catch (e: any) { Alert.alert('Could not send location', e.message); }
  };
  const proof = async (id: string) => {
    const code = (codes[id] || '').trim();
    if (!/^\d{6}$/.test(code)) return Alert.alert('Code', "Enter the recipient's 6-digit code.");
    try {
      const uri = await pickPhoto(true);
      if (!uri) return;
      await tpProof(id, code, uri);
      Alert.alert('Submitted', 'Waiting for confirmation by AgriBridge.');
      load();
    } catch (e: any) { Alert.alert('Could not submit', e.message); }
  };

  if (!rows) return <Center><ActivityIndicator size="large" color="#0B3D1E" /></Center>;
  return (
    <FlatList
      style={{ backgroundColor: '#050B08' }} contentContainerStyle={{ padding: 12 }} data={rows} keyExtractor={(d) => d.id}
      ListHeaderComponent={err ? <Text style={{ color: '#ff6b6b' }}>{err}</Text> : undefined}
      ListEmptyComponent={<Text style={{ textAlign: 'center', color: '#8FA79A', marginTop: 40 }}>No deliveries yet. Claim one under Jobs.</Text>}
      renderItem={({ item }) => {
        const next: string[] = item.next_statuses || [];
        const canProof = item.status === 'in_transit' || item.status === 'at_checkpoint';
        return (
          <View style={s.card}>
            <Text style={s.t}>{item.pickup_location || 'Pickup'} → {item.delivery_location || 'Delivery'}</Text>
            <Text style={s.m}>Status: {String(item.status).replace(/_/g, ' ')} · {item.cargo}</Text>
            {item.transport_fee_ugx != null && <Text style={s.m}>Fee {ugx(item.transport_fee_ugx)}</Text>}
            {!!item.contact_phone && <Text style={s.link} onPress={() => Linking.openURL('tel:' + item.contact_phone)}>Call {item.contact_name || 'farmer'}: {item.contact_phone}</Text>}
            {next.map((n) => (<View key={n} style={{ marginTop: 10 }}><Button title={LABEL[n] || n} onPress={() => advance(item.id, n)} /></View>))}
            {canProof && (
              <>
                <TextInput style={s.in} placeholder="Recipient's 6-digit code" keyboardType="number-pad" maxLength={6} value={codes[item.id] || ''} onChangeText={(v) => setCodes((c) => ({ ...c, [item.id]: v }))} />
                <Button title="Take handover photo and submit" onPress={() => proof(item.id)} />
                <View style={{ height: 8 }} />
                <Button title="Share my location" kind="ghost" onPress={share} />
              </>
            )}
            {item.proof_submitted_at && !item.proof_verified_at && <Text style={s.m}>Proof submitted, waiting for confirmation.</Text>}
          </View>
        );
      }}
    />
  );
}
const s = StyleSheet.create({
  card: { backgroundColor: '#0e1a13', borderRadius: 12, padding: 14, marginBottom: 10 },
  t: { fontWeight: '700', fontSize: 16 }, m: { color: '#8FA79A', marginTop: 3 }, link: { color: '#17E06B', marginTop: 6, fontWeight: '600' },
  in: { backgroundColor: '#050B08', borderRadius: 10, borderWidth: 1, borderColor: '#1c3a28', padding: 12, fontSize: 16, marginVertical: 10 },
});
