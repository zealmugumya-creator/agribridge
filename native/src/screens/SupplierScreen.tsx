import React, { useCallback, useState } from 'react';
import { ActivityIndicator, Alert, FlatList, StyleSheet, View } from 'react-native';
import { Text } from '../ui';
import { useFocusEffect } from '@react-navigation/native';
import { deleteProduct, myProducts, Product } from '../api';
import { Button, Center, ugx } from '../ui';

export default function SupplierScreen({ navigation }: any) {
  const [rows, setRows] = useState<Product[] | null>(null);
  const [err, setErr] = useState('');
  const load = useCallback(async () => { try { setErr(''); setRows(await myProducts()); } catch (e: any) { setErr(e.message); setRows((r) => r ?? []); } }, []);
  useFocusEffect(useCallback(() => { load(); }, [load]));
  if (!rows) return <Center><ActivityIndicator size="large" color="#0B3D1E" /></Center>;
  return (
    <View style={{ flex: 1, backgroundColor: '#050B08' }}>
      <View style={{ padding: 12 }}><Button title="+ Add product" onPress={() => navigation.navigate('AddProduct')} /></View>
      {!!err && <Text style={{ color: '#ff6b6b', marginHorizontal: 16 }}>{err}</Text>}
      <FlatList data={rows} keyExtractor={(p) => p.id} contentContainerStyle={{ padding: 12 }}
        ListEmptyComponent={<Text style={{ textAlign: 'center', color: '#8FA79A', marginTop: 30 }}>No products yet.</Text>}
        renderItem={({ item }) => (
          <View style={s.card}>
            <View style={{ flex: 1 }}>
              <Text style={s.n}>{item.name}</Text>
              <Text style={s.m}>{ugx(item.price)} / {item.unit || 'unit'} · stock {item.stock_qty ?? 0}</Text>
            </View>
            <Text style={s.ed} onPress={() => navigation.navigate('EditProduct', { product: item })}>Edit</Text>
            <Text style={s.rm} onPress={() => Alert.alert('Delete product?', '', [{ text: 'Cancel' }, { text: 'Delete', style: 'destructive', onPress: async () => { try { await deleteProduct(item.id); load(); } catch (e: any) { Alert.alert('Failed', e.message); } } }])}>Delete</Text>
          </View>
        )} />
    </View>
  );
}
const s = StyleSheet.create({ card: { flexDirection: 'row', alignItems: 'center', backgroundColor: '#0e1a13', borderRadius: 12, padding: 14, marginBottom: 10 }, n: { fontWeight: '700', fontSize: 16 }, m: { color: '#8FA79A', marginTop: 2 }, ed: { color: '#17E06B', fontWeight: '700', padding: 8 }, rm: { color: '#ff6b6b', fontWeight: '700', padding: 8 } });
