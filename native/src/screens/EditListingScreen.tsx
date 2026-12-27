import React, { useState } from 'react';
import { Alert, ScrollView, StyleSheet } from 'react-native';
import { Text, TextInput } from '../ui';
import { updateListing } from '../api';
import { Button } from '../ui';

export default function EditListingScreen({ route, navigation }: any) {
  const l = route.params.listing;
  const [f, setF] = useState({ crop: String(l.crop_name || ''), qty: String(l.quantity_kg ?? ''), price: String(l.price_per_kg ?? ''), desc: String(l.description || '') });
  const [busy, setBusy] = useState(false);
  const set = (k: keyof typeof f) => (v: string) => setF((o) => ({ ...o, [k]: v }));
  const save = async () => {
    const qty = Number(f.qty), price = Number(f.price);
    if (f.crop.trim().length < 2) return Alert.alert('Produce', 'Enter the produce name.');
    if (!(price > 0)) return Alert.alert('Price', 'Enter your price per kg in UGX.');
    if (!(qty >= 0)) return Alert.alert('Quantity', 'Enter a valid quantity in kg.');
    setBusy(true);
    try { await updateListing(l.id, { crop_name: f.crop.trim(), price_per_kg: price, quantity_kg: qty, description: f.desc.trim() }); navigation.goBack(); }
    catch (e: any) { Alert.alert('Could not save', e.message); }
    setBusy(false);
  };
  return (
    <ScrollView style={{ backgroundColor: '#050B08' }} contentContainerStyle={{ padding: 20 }} keyboardShouldPersistTaps="handled">
      <Text style={s.l}>Produce</Text><TextInput style={s.in} value={f.crop} onChangeText={set('crop')} />
      <Text style={s.l}>Quantity (kg)</Text><TextInput style={s.in} keyboardType="numeric" value={f.qty} onChangeText={set('qty')} />
      <Text style={s.l}>Price per kg (UGX)</Text><TextInput style={s.in} keyboardType="numeric" value={f.price} onChangeText={set('price')} />
      <Text style={s.l}>Description</Text><TextInput style={[s.in, { height: 90 }]} multiline value={f.desc} onChangeText={set('desc')} />
      <Button title="Save changes" busy={busy} onPress={save} />
    </ScrollView>
  );
}
const s = StyleSheet.create({ l: { fontWeight: '700', marginTop: 8, marginBottom: 4 }, in: { backgroundColor: '#0e1a13', borderRadius: 12, borderWidth: 1, borderColor: '#1c3a28', padding: 12, fontSize: 16 } });
