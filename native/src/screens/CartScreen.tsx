import React from 'react';
import { FlatList, StyleSheet, View } from 'react-native';
import { Text } from '../ui';
import { Button, Center, ugx } from '../ui';
import { useCart } from '../cart';
import { useI18n } from '../i18n';

export default function CartScreen({ navigation }: any) {
  const { lines, setQty, total } = useCart();
  const { t } = useI18n();
  if (!lines.length) return <Center><Text style={{ color: '#8FA79A' }}>{t('empty')}</Text></Center>;
  return (
    <View style={{ flex: 1, backgroundColor: '#050B08' }}>
      <FlatList
        data={lines}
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
