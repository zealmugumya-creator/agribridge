import React, { useState } from 'react';
import { Image, ScrollView, StyleSheet, Text, View } from 'react-native';
import { Button, ugx } from '../ui';
import { useCart } from '../cart';
import { DARK } from '../config';
import { useI18n } from '../i18n';

export default function DetailScreen({ route, navigation }: any) {
  const l = route.params.listing;
  const { add } = useCart();
  const { t } = useI18n();
  const [qty, setQty] = useState(1);
  const unit = l.unit || l.sale_unit || 'kg';
  const max = Number(l.quantity_kg) > 0 ? Number(l.quantity_kg) : 9999;

  return (
    <ScrollView style={{ flex: 1, backgroundColor: '#F4FAF5' }} contentContainerStyle={{ padding: 16 }}>
      {l.image_url?.startsWith('http') && <Image source={{ uri: l.image_url }} style={s.img} />}
      <Text style={s.name}>{l.crop_name}</Text>
      <Text style={s.price}>{ugx(l.price_per_kg)} / {unit}</Text>
      <Text style={s.meta}>Farmer: {l.farmers?.full_name || l.farmer_name || 'Local farmer'}</Text>
      {!!l.district && <Text style={s.meta}>District: {l.district}</Text>}
      {Number(l.quantity_kg) > 0 && <Text style={s.meta}>Available: {l.quantity_kg} {unit}</Text>}
      <View style={s.row}>
        <Button title="−" kind="ghost" onPress={() => setQty(Math.max(1, qty - 1))} />
        <Text style={s.qty}>{qty} {unit}</Text>
        <Button title="+" kind="ghost" onPress={() => setQty(Math.min(max, qty + 1))} />
      </View>
      <Text style={s.total}>Total {ugx(l.price_per_kg * qty)}</Text>
      <Button
        title={t('addToCart')}
        onPress={() => {
          add({ id: l.id, name: l.crop_name, price: Number(l.price_per_kg), qty, unit, farmerId: l.farmer_id });
          navigation.navigate('Tabs', { screen: 'Cart' });
        }}
      />
    </ScrollView>
  );
}

const s = StyleSheet.create({
  img: { width: '100%', height: 220, borderRadius: 14, marginBottom: 14 },
  name: { fontSize: 26, fontWeight: '800', color: DARK },
  price: { fontSize: 20, fontWeight: '700', color: '#1B7F3B', marginVertical: 6 },
  meta: { color: '#556', marginTop: 2 },
  row: { flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', marginVertical: 20, gap: 12 },
  qty: { fontSize: 18, fontWeight: '700' },
  total: { fontSize: 18, fontWeight: '700', marginBottom: 14, textAlign: 'center' },
});
