import React, { useState } from 'react';
import { Image, Pressable, ScrollView, StyleSheet, View } from 'react-native';
import { BG, BORDER, CARD, GREEN, INK, MUTED } from '../config';
import { useCart } from '../cart';
import { Text } from '../ui';
import { SUPPLY_LABEL, SupplyItem, supplyImg, supplyLine } from '../api_supply';

export default function SupplyDetailScreen({ navigation, route }: any) {
  const p: SupplyItem = route.params.product;
  const { add } = useCart();
  const [qty, setQty] = useState(1);
  const src = supplyImg(p.img, 800, 450);
  return (
    <ScrollView style={{ flex: 1, backgroundColor: BG }} contentContainerStyle={{ paddingBottom: 30 }}>
      <View style={s.imgBox}>{src ? <Image source={{ uri: src }} style={{ width: '100%', height: '100%' }} resizeMode="cover" /> : <Text style={{ fontSize: 18 }}>{SUPPLY_LABEL[p.cat] || '📦'}</Text>}</View>
      <View style={s.body}>
        <Text style={s.tag}>{p.badge || SUPPLY_LABEL[p.cat] || ''}</Text>
        <Text style={s.name}>{p.name}</Text>
        {SUPPLY_LABEL[p.cat] ? <Text style={s.meta}>{SUPPLY_LABEL[p.cat]}</Text> : null}
        <Text style={s.desc}>{p.desc}</Text>
        {p.brand ? <Text style={s.meta}>🏷️ {p.brand}</Text> : null}
        {p.supplier ? <Text style={s.meta}>🏪 {p.supplier}</Text> : null}
        {p.stock != null && (p.stock as any) !== '' ? <Text style={s.meta}>📦 {Number(p.stock).toLocaleString('en-US')} in stock</Text> : null}
        <Text style={s.price}>UGX {p.price.toLocaleString('en-US')}</Text>
        <Text style={s.meta}>per {p.unit}</Text>
        <View style={s.qtyRow}>
          <Pressable style={s.qb} onPress={() => setQty(Math.max(1, qty - 1))}><Text style={s.qbT}>−</Text></Pressable>
          <Text style={{ fontSize: 18, fontWeight: '800', minWidth: 30, textAlign: 'center' }}>{qty}</Text>
          <Pressable style={s.qb} onPress={() => setQty(qty + 1)}><Text style={s.qbT}>+</Text></Pressable>
        </View>
        <Pressable style={s.add} onPress={() => { add({ ...supplyLine(p), qty }); navigation.goBack(); }}>
          <Text style={s.addT}>🛒 Order · UGX {(p.price * qty).toLocaleString('en-US')}</Text>
        </Pressable>
      </View>
    </ScrollView>
  );
}

const s = StyleSheet.create({
  imgBox: { width: '100%', height: 240, backgroundColor: '#0f1d14', alignItems: 'center', justifyContent: 'center' },
  body: { padding: 16, gap: 6 },
  tag: { fontSize: 12, fontWeight: '800', color: GREEN },
  name: { fontSize: 22, fontWeight: '800' },
  desc: { fontSize: 14, color: MUTED, lineHeight: 20, marginVertical: 4 },
  meta: { fontSize: 13, color: MUTED },
  price: { fontSize: 24, fontWeight: '800', color: '#5BFF9E', marginTop: 8 },
  qtyRow: { flexDirection: 'row', alignItems: 'center', gap: 14, marginVertical: 14 },
  qb: { width: 40, height: 40, borderRadius: 10, backgroundColor: CARD, borderWidth: 1, borderColor: BORDER, alignItems: 'center', justifyContent: 'center' },
  qbT: { fontSize: 20, fontWeight: '800' },
  add: { backgroundColor: GREEN, borderRadius: 12, paddingVertical: 14, alignItems: 'center' },
  addT: { color: INK, fontWeight: '800', fontSize: 16 },
});
