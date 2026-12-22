import React, { useState } from 'react';
import { Alert, ScrollView, StyleSheet, Text, TextInput } from 'react-native';
import { createListing } from '../api';
import { Button } from '../ui';

export default function AddListingScreen({ navigation }: any) {
  const [f, setF] = useState({ crop: '', qty: '', price: '', district: '', desc: '' });
  const [busy, setBusy] = useState(false);
  const set = (k: keyof typeof f) => (v: string) => setF((o) => ({ ...o, [k]: v }));

  const save = async () => {
    const qty = Number(f.qty), price = Number(f.price);
    if (f.crop.trim().length < 2) return Alert.alert('Produce', 'What are you selling? e.g. Maize');
    if (!(qty > 0)) return Alert.alert('Quantity', 'Enter how many kg you have.');
    if (!(price > 0)) return Alert.alert('Price', 'Enter your price per kg in UGX.');
    setBusy(true);
    try {
      await createListing({ crop_name: f.crop.trim(), quantity_kg: qty, price_per_kg: price, district: f.district.trim(), description: f.desc.trim() });
      Alert.alert('Listed', 'Your produce is now on the market.');
      navigation.goBack();
    } catch (e: any) { Alert.alert('Could not list', e.message); }
    setBusy(false);
  };

  return (
    <ScrollView style={{ backgroundColor: '#F4FAF5' }} contentContainerStyle={{ padding: 20 }} keyboardShouldPersistTaps="handled">
      <Text style={s.l}>Produce</Text>
      <TextInput style={s.in} placeholder="e.g. Maize" value={f.crop} onChangeText={set('crop')} />
      <Text style={s.l}>Quantity (kg)</Text>
      <TextInput style={s.in} keyboardType="numeric" value={f.qty} onChangeText={set('qty')} />
      <Text style={s.l}>Price per kg (UGX)</Text>
      <TextInput style={s.in} keyboardType="numeric" value={f.price} onChangeText={set('price')} />
      <Text style={s.l}>District</Text>
      <TextInput style={s.in} value={f.district} onChangeText={set('district')} />
      <Text style={s.l}>Description (optional)</Text>
      <TextInput style={[s.in, { height: 90 }]} multiline value={f.desc} onChangeText={set('desc')} />
      <Button title="Publish listing" busy={busy} onPress={save} />
    </ScrollView>
  );
}
const s = StyleSheet.create({
  l: { fontWeight: '700', marginTop: 8, marginBottom: 4 },
  in: { backgroundColor: '#fff', borderRadius: 12, borderWidth: 1, borderColor: '#cfe3d4', padding: 12, fontSize: 16 },
});
