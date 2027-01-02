import React, { useState } from 'react';
import { Alert, ScrollView, StyleSheet } from 'react-native';
import { Text, TextInput } from '../ui';
import { updateProduct } from '../api';
import { Button } from '../ui';

export default function EditProductScreen({ route, navigation }: any) {
  const p = route.params.product;
  const [f, setF] = useState({ name: String(p.name || ''), price: String(p.price ?? ''), stock: String(p.stock_qty ?? ''), desc: String(p.description || '') });
  const [busy, setBusy] = useState(false);
  const set = (k: keyof typeof f) => (v: string) => setF((o) => ({ ...o, [k]: v }));
  const save = async () => {
    const price = Number(f.price), stock = Number(f.stock);
    if (f.name.trim().length < 2) return Alert.alert('Name', 'Enter the product name.');
    if (!(price > 0)) return Alert.alert('Price', 'Enter the price in UGX.');
    setBusy(true);
    try { await updateProduct(p.id, { name: f.name.trim(), price, stock_qty: stock >= 0 ? stock : 0, description: f.desc.trim() }); navigation.goBack(); }
    catch (e: any) { Alert.alert('Could not save', e.message); }
    setBusy(false);
  };
  return (
    <ScrollView style={{ backgroundColor: '#050B08' }} contentContainerStyle={{ padding: 20 }} keyboardShouldPersistTaps="handled">
      <Text style={s.l}>Product name</Text><TextInput style={s.in} value={f.name} onChangeText={set('name')} />
      <Text style={s.l}>Price (UGX)</Text><TextInput style={s.in} keyboardType="numeric" value={f.price} onChangeText={set('price')} />
      <Text style={s.l}>Stock quantity</Text><TextInput style={s.in} keyboardType="numeric" value={f.stock} onChangeText={set('stock')} />
      <Text style={s.l}>Description</Text><TextInput style={[s.in, { height: 80 }]} multiline value={f.desc} onChangeText={set('desc')} />
      <Button title="Save changes" busy={busy} onPress={save} />
    </ScrollView>
  );
}
const s = StyleSheet.create({ l: { fontWeight: '700', marginTop: 8, marginBottom: 4 }, in: { backgroundColor: '#0e1a13', borderRadius: 12, borderWidth: 1, borderColor: '#1c3a28', padding: 12, fontSize: 16 } });
