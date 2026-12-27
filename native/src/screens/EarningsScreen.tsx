import React, { useCallback, useState } from 'react';
import { ActivityIndicator, ScrollView, StyleSheet, View } from 'react-native';
import { Text } from '../ui';
import { useFocusEffect } from '@react-navigation/native';
import { tpEarnings } from '../api';
import { Center, ugx } from '../ui';

export default function EarningsScreen() {
  const [d, setD] = useState<any>(null);
  const [err, setErr] = useState('');
  useFocusEffect(useCallback(() => { tpEarnings().then(setD).catch((e) => setErr(e.message)); }, []));
  if (err) return <Center><Text style={{ color: '#ff6b6b' }}>{err}</Text></Center>;
  if (!d) return <Center><ActivityIndicator size="large" color="#0B3D1E" /></Center>;
  const Stat = ({ k, v }: { k: string; v: string }) => (<View style={s.stat}><Text style={s.v}>{v}</Text><Text style={s.k}>{k}</Text></View>);
  return (
    <ScrollView style={{ backgroundColor: '#050B08' }} contentContainerStyle={{ padding: 16 }}>
      <View style={s.grid}>
        <Stat k="Jobs" v={String(d.jobs_total ?? 0)} />
        <Stat k="Completed" v={String(d.jobs_completed ?? 0)} />
        <Stat k="In progress" v={String(d.jobs_in_progress ?? 0)} />
        <Stat k="Fees agreed" v={d.fee_agreed_total_ugx != null ? ugx(d.fee_agreed_total_ugx) : '—'} />
        <Stat k="Fees on completed" v={d.fee_completed_total_ugx != null ? ugx(d.fee_completed_total_ugx) : '—'} />
      </View>
      {!!d.payment_note && <Text style={s.note}>{d.payment_note}</Text>}
    </ScrollView>
  );
}
const s = StyleSheet.create({
  grid: { flexDirection: 'row', flexWrap: 'wrap', gap: 10 },
  stat: { backgroundColor: '#0e1a13', borderRadius: 12, padding: 14, minWidth: '47%', flexGrow: 1 },
  v: { fontSize: 20, fontWeight: '800', color: '#EAF4EC' }, k: { color: '#8FA79A', marginTop: 2 },
  note: { marginTop: 16, color: '#8FA79A' },
});
