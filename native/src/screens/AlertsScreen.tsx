import React, { useCallback, useState } from 'react';
import { ActivityIndicator, FlatList, StyleSheet, Text, View } from 'react-native';
import { useFocusEffect } from '@react-navigation/native';
import { markAllRead, notifications } from '../api';
import { Center } from '../ui';

export default function AlertsScreen() {
  const [rows, setRows] = useState<any[] | null>(null);
  const [err, setErr] = useState('');
  useFocusEffect(useCallback(() => {
    notifications().then((r) => { setRows(r.notifications || []); markAllRead().catch(() => {}); }).catch((e) => { setErr(e.message); setRows([]); });
  }, []));
  if (!rows) return <Center><ActivityIndicator size="large" color="#0B3D1E" /></Center>;
  return (
    <FlatList
      style={{ backgroundColor: '#F4FAF5' }} contentContainerStyle={{ padding: 12 }} data={rows} keyExtractor={(n, i) => String(n.id ?? i)}
      ListHeaderComponent={err ? <Text style={{ color: '#b3261e' }}>{err}</Text> : undefined}
      ListEmptyComponent={<Text style={{ textAlign: 'center', color: '#667', marginTop: 40 }}>No notifications.</Text>}
      renderItem={({ item }) => (
        <View style={s.card}>
          <Text style={s.t}>{item.subject || item.title || 'AgriBridge'}</Text>
          <Text style={s.b}>{item.body || item.message || item.payload?.message || ''}</Text>
          <Text style={s.d}>{item.created_at ? new Date(item.created_at).toLocaleString() : ''}</Text>
        </View>
      )}
    />
  );
}
const s = StyleSheet.create({ card: { backgroundColor: '#fff', borderRadius: 12, padding: 14, marginBottom: 10 }, t: { fontWeight: '700', fontSize: 15 }, b: { marginTop: 4 }, d: { color: '#889', marginTop: 6, fontSize: 12 } });
