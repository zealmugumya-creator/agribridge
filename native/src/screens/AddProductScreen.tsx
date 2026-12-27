import React, { useState } from 'react';
import { Alert, Image, ScrollView, StyleSheet } from 'react-native';
import { Text, TextInput } from '../ui';
import { addProduct, uploadPhoto } from '../api';
import { pickPhoto } from '../photo';
import { Button } from '../ui';

export default function AddProductScreen({ navigation }: any) {
  const [f, setF] = useState({ name: '', category: 'fertilizer', brand: '', price: '', unit: 'bag', stock: '', desc: '' });
  const [photo, setPhoto] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const set = (k: keyof typeof f) => (v: string) => setF((o) => ({ ...o, [k]: v }));
  const save = async () => {
    const price = Number(f.price), stock = Number(f.stock);
    if (f.name.trim().length < 2) return Alert.alert('Name', 'Enter the product name.');
    if (!(price > 0)) return Alert.alert('Price', 'Enter the price in UGX.');
    setBusy(true);
    try {
      const image_url = photo ? await uploadPhoto(photo, 'supplies') : undefined;
      await addProduct({ name: f.name.trim(), category: f.category.trim() || 'other', brand: f.brand.trim(), price, unit: f.unit.trim() || 'unit', stock_qty: stock > 0 ? stock : 0, description: f.desc.trim(), image_url });
      Alert.alert('Saved', 'Your product is listed.'); navigation.goBack();
    } catch (e: any) { Alert.alert('Could not save', e.message); }
    setBusy(false);
  };
  return (
    <ScrollView style={{ backgroundColor: '#050B08' }} contentContainerStyle={{ padding: 20 }} keyboardShouldPersistTaps="handled">
      {photo && <Image source={{ uri: photo }} style={{ width: '100%', height: 180, borderRadius: 12, marginBottom: 10 }} />}
      <Button title={photo ? 'Change photo' : 'Add photo'} kind="ghost" onPress={async () => { try { const u = await pickPhoto(); if (u) setPhoto(u); } catch (e: any) { Alert.alert('Photo', e.message); } }} />
      {([['Product name', 'name'], ['Category (fertilizer, seed, tool…)', 'category'], ['Brand', 'brand'], ['Price (UGX)', 'price'], ['Unit (bag, kg, litre)', 'unit'], ['Stock quantity', 'stock']] as const).map(([l, k]) => (
        <React.Fragment key={k}><Text style={s.l}>{l}</Text><TextInput style={s.in} keyboardType={k === 'price' || k === 'stock' ? 'numeric' : 'default'} value={f[k]} onChangeText={set(k)} /></React.Fragment>
      ))}
      <Text style={s.l}>Description</Text>
      <TextInput style={[s.in, { height: 80 }]} multiline value={f.desc} onChangeText={set('desc')} />
      <Button title="Save product" busy={busy} onPress={save} />
    </ScrollView>
  );
}
const s = StyleSheet.create({ l: { fontWeight: '700', marginTop: 10, marginBottom: 4 }, in: { backgroundColor: '#0e1a13', borderRadius: 12, borderWidth: 1, borderColor: '#1c3a28', padding: 12, fontSize: 16 } });
