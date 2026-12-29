import React from 'react';
import { Linking, Pressable, ScrollView, StyleSheet, View } from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';
import { useAuth } from '../auth';
import { BG, BORDER, CARD, MUTED, WEBSITE } from '../config';
import { Text } from '../ui';

type Item = { ic: string; label: string; go: string | { web: string } };

export default function MoreScreen({ navigation }: any) {
  const { role } = useAuth();
  const mine: Item[] = [
    { ic: '🛒', label: 'Cart', go: 'Cart' }, { ic: '📦', label: 'Orders', go: 'Orders' },
    { ic: '👤', label: 'Account', go: 'Account' }, { ic: '🔔', label: 'Alerts', go: 'Alerts' },
    { ic: '🚚', label: 'Track', go: 'Track' }, { ic: '🐄', label: 'Animals', go: 'Animals' },
  ];
  if (role === 'farmer') mine.push({ ic: '🌾', label: 'My produce', go: 'Sell' }, { ic: '📥', label: 'Received', go: 'Received' });
  if (role === 'transporter') mine.push({ ic: '🚛', label: 'Jobs', go: 'Jobs' }, { ic: '📍', label: 'My deliveries', go: 'MyDeliveries' }, { ic: '💰', label: 'Earnings', go: 'Earnings' });
  if (role === 'supplier') mine.push({ ic: '🧰', label: 'My products', go: 'Products' });
  const site: Item[] = [
    { ic: '🌿', label: 'Crops', go: 'Crops' }, { ic: '🩺', label: 'AI Doctor', go: 'Doctor' },
    { ic: '🎓', label: 'Learn', go: 'Learn' }, { ic: '🏪', label: 'Supply', go: 'Supply' }, { ic: '💰', label: 'Finance', go: 'Finance' },
    { ic: '🏢', label: 'B2B', go: 'B2B' }, { ic: '🌱', label: 'Community', go: 'Community' }, { ic: '❄️', label: 'Cold Chain', go: 'ColdChain' },
    { ic: '🌍', label: 'Export', go: 'Export' }, { ic: '📱', label: 'USSD', go: 'Ussd' }, { ic: '💡', label: 'About', go: 'About' },
    { ic: '✉️', label: 'Contact', go: 'Contact' },
  ];
  const go = (i: Item) => (typeof i.go === 'string' ? navigation.navigate(i.go) : Linking.openURL(i.go.web));
  const grid = (list: Item[]) => (
    <View style={s.grid}>
      {list.map((i) => (
        <Pressable key={i.label} style={s.cell} onPress={() => go(i)}>
          <View style={s.tile}><Text style={{ fontSize: 26 }}>{i.ic}</Text></View>
          <Text style={s.lbl} numberOfLines={1}>{i.label}</Text>
        </Pressable>
      ))}
    </View>
  );
  return (
    <SafeAreaView style={{ flex: 1, backgroundColor: BG }} edges={['top']}>
      <ScrollView contentContainerStyle={{ padding: 16 }}>
        <Text style={s.h}>All features</Text>
        {grid(mine)}
        <Text style={s.sec}>Explore AgriBridge</Text>
        {grid(site)}
      </ScrollView>
    </SafeAreaView>
  );
}
const s = StyleSheet.create({
  h: { fontSize: 22, fontWeight: '800', color: '#fff', marginBottom: 12 },
  sec: { fontSize: 16, fontWeight: '800', color: '#fff', marginTop: 22 },
  note: { fontSize: 12, color: MUTED, marginBottom: 10, marginTop: 2 },
  grid: { flexDirection: 'row', flexWrap: 'wrap' },
  cell: { width: '25%', alignItems: 'center', marginBottom: 14 },
  tile: { width: 62, height: 62, borderRadius: 18, backgroundColor: CARD, borderWidth: 1, borderColor: BORDER, alignItems: 'center', justifyContent: 'center', marginBottom: 5 },
  lbl: { fontSize: 11.5, fontWeight: '700', color: MUTED, textAlign: 'center' },
});
