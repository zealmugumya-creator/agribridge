import React, { useState } from 'react';
import { Image, Linking, ScrollView, StyleSheet, View } from 'react-native';
import { animalEmoji } from '../api';
import { BORDER, CARD, GREEN, MUTED } from '../config';
import { useCart } from '../cart';
import { Button, Text, ugx } from '../ui';
import { animalLine } from './AnimalsScreen';

export default function AnimalDetailScreen({ route, navigation }: any) {
  const a = route.params.animal;
  const { add } = useCart();
  const [qty, setQty] = useState(1);
  const max = Number(a.qty) > 0 ? Number(a.qty) : 1;
  const out = !(Number(a.qty) > 0);
  const unit = a.unit || 'head';
  return (
    <ScrollView style={{ flex: 1, backgroundColor: '#050B08' }} contentContainerStyle={{ padding: 16 }}>
      {a.image_url?.startsWith('http') ? <Image source={{ uri: a.image_url }} style={s.img} /> : <View style={[s.img, s.noImg]}><Text style={{ fontSize: 80 }}>{animalEmoji(a.name)}</Text></View>}
      <Text style={s.name}>{a.name}</Text>
      <View style={s.row}>
        {a.maaif_certified ? <Text style={[s.b, { backgroundColor: '#43a047' }]}>✅ MAAIF Certified</Text> : null}
        {a.health_cert ? <Text style={[s.b, { backgroundColor: '#0288d1' }]}>🩺 Vet Certificate</Text> : null}
      </View>
      <Text style={s.price}>{ugx(Number(a.price))} / {unit}</Text>
      <View style={s.box}>
        <Text style={s.meta}>Seller: {a.farmer_name || 'Local Farmer'}</Text>
        {a.species ? <Text style={s.meta}>Type: {a.species}</Text> : null}
        {a.district ? <Text style={s.meta}>📍 {a.district}</Text> : null}
        <Text style={s.meta}>Available: {Number(a.qty) || 0} {unit}</Text>
      </View>
      {a.description ? <Text style={s.desc}>{a.description}</Text> : null}
      {a.video_url ? <Text style={s.link} onPress={() => Linking.openURL(a.video_url)}>🎥 Watch video</Text> : null}
      {!out && (
        <View style={s.qtyRow}>
          <Button title="−" kind="ghost" onPress={() => setQty(Math.max(1, qty - 1))} />
          <Text style={s.qty}>{qty} {unit}</Text>
          <Button title="+" kind="ghost" onPress={() => setQty(Math.min(max, qty + 1))} />
        </View>
      )}
      {!out && <Text style={s.total}>Total {ugx(Number(a.price) * qty)}</Text>}
      <Button title={out ? 'Out of stock' : '🛒 Add to Basket'} disabled={out} onPress={() => { add({ ...animalLine(a), qty }); navigation.navigate('Tabs', { screen: 'Cart' }); }} />
    </ScrollView>
  );
}
const s = StyleSheet.create({
  img: { width: '100%', aspectRatio: 1.3, borderRadius: 16, marginBottom: 14 },
  noImg: { backgroundColor: CARD, borderWidth: 1, borderColor: BORDER, alignItems: 'center', justifyContent: 'center' },
  name: { fontSize: 24, fontWeight: '800', color: '#fff' },
  row: { flexDirection: 'row', gap: 8, marginTop: 8, flexWrap: 'wrap' },
  b: { color: '#fff', fontSize: 11.5, fontWeight: '800', paddingHorizontal: 10, paddingVertical: 4, borderRadius: 12, overflow: 'hidden' },
  price: { fontSize: 22, fontWeight: '800', color: '#5BFF9E', marginVertical: 12 },
  box: { backgroundColor: CARD, borderWidth: 1, borderColor: BORDER, borderRadius: 14, padding: 14, gap: 4, marginBottom: 12 },
  meta: { color: MUTED, fontSize: 14 },
  desc: { color: '#EAF4EC', fontSize: 14.5, lineHeight: 21, marginBottom: 12 },
  link: { color: GREEN, fontWeight: '700', marginBottom: 12 },
  qtyRow: { flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', marginVertical: 8 },
  qty: { fontSize: 18, fontWeight: '800', color: '#fff' },
  total: { fontSize: 18, fontWeight: '800', color: '#fff', marginVertical: 10 },
});
