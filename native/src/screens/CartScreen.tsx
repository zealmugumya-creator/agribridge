import React from 'react';
import { FlatList, Pressable, StyleSheet, View } from 'react-native';
import { Text } from '../ui';
import { Button, Center, ugx } from '../ui';
import { useCart } from '../cart';
import { useI18n } from '../i18n';

export default function CartScreen({ navigation }: any) {
  const { lines, setQty, total } = useCart();
  const { t } = useI18n();
  const Head = ({ n }: { n: number }) => (
    <View style={{ flexDirection: 'row', alignItems: 'center', gap: 14, padding: 16, paddingTop: 22 }}>
      <Pressable onPress={() => navigation.navigate('Home')} style={{ width: 52, height: 52, borderRadius: 16, borderWidth: 1, borderColor: '#1c3a28', backgroundColor: '#0c150f', alignItems: 'center', justifyContent: 'center' }}><Text style={{ fontSize: 26, color: '#EAF4EC' }}>‹</Text></Pressable>
      <Text style={{ flex: 1, fontSize: 24, fontWeight: '800', color: '#fff' }}>My Cart</Text>
      <Text style={{ color: '#8FA79A', fontWeight: '700', fontSize: 16 }}>{n} item{n === 1 ? '' : 's'}</Text>
    </View>
  );
  if (!lines.length) return (
    <View style={{ flex: 1, backgroundColor: '#050B08' }}>
      <Head n={0} />
      <View style={{ alignItems: 'center', marginTop: 70 }}>
        <Text style={{ fontSize: 90 }}>🛒</Text>
        <Text style={{ fontSize: 26, fontWeight: '800', color: '#fff', marginTop: 16 }}>Your cart is empty</Text>
        <Text style={{ fontSize: 18, color: '#8FA79A', marginTop: 12, textAlign: 'center' }}>Browse fresh produce from Uganda's farmers</Text>
        <Pressable onPress={() => navigation.navigate('Market')} style={{ backgroundColor: '#17e06b', borderRadius: 14, paddingHorizontal: 30, paddingVertical: 16, marginTop: 26 }}><Text style={{ color: '#032410', fontWeight: '800', fontSize: 19 }}>Shop Now →</Text></Pressable>
      </View>
    </View>
  );
  return (
    <View style={{ flex: 1, backgroundColor: '#050B08' }}>
      <FlatList
        data={lines}
        ListHeaderComponent={<Head n={lines.length} />}
        keyExtractor={(l) => l.id}
        contentContainerStyle={{ padding: 12 }}
        renderItem={({ item }) => (
          <View style={s.row}>
            <View style={{ flex: 1 }}>
              <Text style={s.name}>{item.name}</Text>
              <Text style={s.meta}>{ugx(item.price)} / {item.unit}</Text>
            </View>
            <Text style={s.step} onPress={() => setQty(item.id, item.qty - 1)}>−</Text>
            <Text style={s.qty}>{item.qty}</Text>
            <Text style={s.step} onPress={() => setQty(item.id, item.qty + 1)}>+</Text>
          </View>
        )}
      />
      <View style={s.foot}>
        <Text style={s.total}>{t('total')} {ugx(total)}</Text>
        <Button title={t('checkout')} onPress={() => navigation.navigate('Checkout')} />
      </View>
    </View>
  );
}

const s = StyleSheet.create({
  row: { flexDirection: 'row', alignItems: 'center', backgroundColor: '#0e1a13', borderRadius: 12, padding: 12, marginBottom: 10 },
  name: { fontWeight: '700', fontSize: 16 },
  meta: { color: '#8FA79A' },
  step: { fontSize: 26, paddingHorizontal: 14, color: '#17E06B' },
  qty: { fontSize: 16, fontWeight: '700', minWidth: 24, textAlign: 'center' },
  foot: { padding: 16, backgroundColor: '#0e1a13' },
  total: { fontSize: 18, fontWeight: '800', marginBottom: 10, textAlign: 'center' },
});
