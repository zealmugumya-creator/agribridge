import React, { useCallback, useState } from 'react';
import { ActivityIndicator, Alert, FlatList, StyleSheet, Switch, View } from 'react-native';
import { Text } from '../ui';
import { useFocusEffect } from '@react-navigation/native';
import { tpAvailability, tpClaim, tpJobs, tpMe } from '../api';
import { Button, Center, ugx } from '../ui';

export default function JobsScreen() {
  const [jobs, setJobs] = useState<any[] | null>(null);
  const [avail, setAvail] = useState(false);
  const [err, setErr] = useState('');
  const load = useCallback(async () => {
    try {
      setErr('');
      const [me, j] = await Promise.all([tpMe(), tpJobs()]);
      setAvail(!!me.is_available); setJobs(j.jobs || []);
    } catch (e: any) { setErr(e.message); setJobs((x) => x ?? []); }
  }, []);
  useFocusEffect(useCallback(() => { load(); }, [load]));

  if (!jobs) return <Center><ActivityIndicator size="large" color="#0B3D1E" /></Center>;
  return (
    <View style={{ flex: 1, backgroundColor: '#050B08' }}>
      <View style={s.bar}>
        <Text style={{ fontWeight: '700', fontSize: 16 }}>Available for jobs</Text>
        <Switch value={avail} onValueChange={async (v) => { setAvail(v); try { await tpAvailability(v); } catch (e: any) { setAvail(!v); Alert.alert('Failed', e.message); } }} />
      </View>
      {!!err && <Text style={{ color: '#ff6b6b', marginHorizontal: 16 }}>{err}</Text>}
      <FlatList
        data={jobs} keyExtractor={(j) => j.delivery_id} contentContainerStyle={{ padding: 12 }}
        ListEmptyComponent={<Text style={{ textAlign: 'center', color: '#8FA79A', marginTop: 40 }}>No open jobs right now.</Text>}
        renderItem={({ item }) => (
          <View style={s.card}>
            <Text style={s.t}>{item.pickup_location || 'Pickup'} → {item.delivery_location || 'Delivery'}</Text>
            <Text style={s.m}>{item.cargo}{item.quantity_kg ? ' · ' + item.quantity_kg + ' kg' : ''}</Text>
            {item.transport_fee_ugx != null && <Text style={s.fee}>Fee {ugx(item.transport_fee_ugx)}</Text>}
            <View style={{ height: 10 }} />
            <Button title="Take this job" onPress={async () => { try { await tpClaim(item.delivery_id); Alert.alert('Job claimed', 'Find it under My deliveries.'); load(); } catch (e: any) { Alert.alert('Could not claim', e.message); load(); } }} />
          </View>
        )}
      />
    </View>
  );
}
const s = StyleSheet.create({
  bar: { flexDirection: 'row', justifyContent: 'space-between', alignItems: 'center', padding: 16, backgroundColor: '#0e1a13' },
  card: { backgroundColor: '#0e1a13', borderRadius: 12, padding: 14, marginBottom: 10 },
  t: { fontWeight: '700', fontSize: 16 }, m: { color: '#8FA79A', marginTop: 3 }, fee: { fontWeight: '700', color: '#17E06B', marginTop: 6 },
});
