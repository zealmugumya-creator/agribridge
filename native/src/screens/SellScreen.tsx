import React, { useCallback, useState } from 'react';
import { ActivityIndicator, Alert, FlatList, StyleSheet, Text, View } from 'react-native';
import { useFocusEffect } from '@react-navigation/native';
import { Listing, myListings, removeListing } from '../api';
import { Button, Center, ugx } from '../ui';

export default function SellScreen({ navigation }: any) {
  const [rows, setRows] = useState<(Listing & { is_available?: boolean })[] | null>(null);
  const [err, setErr] = useState('');
  const load = useCallback(async () => {
    try { setErr(''); setRows(await myListings()); } catch (e: any) { setErr(e.message); setRows((r) => r ?? []); }
  }, []);
  useFocusEffect(useCallback(() => { load(); }, [load]));
  if (!rows) return <Center><ActivityIndicator size="large" color="#0B3D1E" /></Center>;
  return (
    <View style={{ flex: 1, backgroundColor: '#F4FAF5' }}>
      <View style={{ padding: 12 }}><Button title="+ Add produce" onPress={() => navigation.navigate('AddListing')} /></View>
      {!!err && <Text style={{ color: '#b3261e', marginHorizontal: 16 }}>{err}</Text>}
      <FlatList
        data={rows}
        keyExtractor={(l) => l.id}
        contentContainerStyle={{ padding: 12 }}
        ListEmptyComponent={<Text style={{ textAlign: 'center', color: '#667', marginTop: 30 }}>You have not listed anything yet.</Text>}
        renderItem={({ item }) => (
          <View style={s.card}>
            <View style={{ flex: 1 }}>
              <Text style={s.name}>{item.crop_name}</Text>
              <Text style={s.meta}>{item.quantity_kg} kg · {ugx(item.price_per_kg)}/kg · {item.is_available === false ? 'hidden' : 'live'}</Text>
            </View>
            <Text style={s.ed} onPress={() => navigation.navigate('EditListing', { listing: item })}>Edit</Text>
            {item.is_available !== false && (
              <Text style={s.rm} onPress={() => Alert.alert('Remove listing?', 'Buyers will no longer see it.', [{ text: 'Cancel' }, { text: 'Remove', style: 'destructive', onPress: async () => { try { await removeListing(item.id); load(); } catch (e: any) { Alert.alert('Failed', e.message); } } }])}>Remove</Text>
            )}
          </View>
        )}
      />
    </View>
  );
}
const s = StyleSheet.create({
  card: { flexDirection: 'row', alignItems: 'center', backgroundColor: '#fff', borderRadius: 12, padding: 14, marginBottom: 10 },
  name: { fontWeight: '700', fontSize: 16 },
  meta: { color: '#667', marginTop: 2 },
  ed: { color: '#1B7F3B', fontWeight: '700', padding: 8 },
  rm: { color: '#b3261e', fontWeight: '700', padding: 8 },
});
