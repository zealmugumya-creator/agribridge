import React from 'react';
import { Pressable, StyleSheet, View } from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';
import { BORDER, GREEN, MUTED } from './config';
import { useAuth } from './auth';
import { Text } from './ui';

const ITEMS: Record<string, [string, string]> = { Home: ['🏠', 'Home'], Market: ['🛒', 'Market'], Prices: ['📊', 'Prices'], More: ['☰', 'More'], Sell: ['🌾', 'Produce'], Received: ['📥', 'Orders'], FarmerEarnings: ['💰', 'Earnings'] };
const MORE_FARMER: [string, string] = ['👤', 'More'];

// Same five-slot bar as the website: Home, Market, AI orb, Prices, More.
export default function BottomBar({ state, navigation }: any) {
  const insets = useSafeAreaInsets();
  const { role } = useAuth();
  const farmer = role === 'farmer';
  const current = state.routes[state.index]?.name;
  const item = (name: string) => {
    const [ic, label] = farmer && name === 'More' ? MORE_FARMER : ITEMS[name];
    const on = current === name;
    return (
      <Pressable key={name} style={s.item} onPress={() => navigation.navigate(name)}>
        <Text style={[s.ic, !on && { opacity: 0.75 }, on && { textShadowColor: GREEN, textShadowRadius: 10 }]}>{ic}</Text>
        <Text style={[s.lbl, { color: on ? GREEN : MUTED }]}>{label}</Text>
      </Pressable>
    );
  };
  return (
    <View style={[s.bar, { paddingBottom: insets.bottom }]}>
      {farmer ? <>{item('Home')}{item('Sell')}{item('Received')}{item('FarmerEarnings')}{item('More')}</> : <>
      {item('Home')}{item('Market')}
      <Pressable style={s.orbWrap} onPress={() => navigation.navigate('Doctor')}>
        <View style={s.orb}>
          <View style={s.eyes}><View style={s.eye} /><View style={s.eye} /></View>
          <View style={s.smile} />
        </View>
      </Pressable>
      {item('Prices')}{item('More')}</>}
    </View>
  );
}

const s = StyleSheet.create({
  bar: { flexDirection: 'row', alignItems: 'flex-end', justifyContent: 'space-around', backgroundColor: '#050B08', borderTopWidth: 1, borderTopColor: BORDER, minHeight: 64 },
  item: { flex: 1, alignItems: 'center', justifyContent: 'center', paddingVertical: 8, gap: 3 },
  ic: { fontSize: 24 },
  lbl: { fontSize: 12, fontWeight: '500' },
  orbWrap: { marginBottom: 14, alignItems: 'center' },
  orb: { width: 54, height: 54, borderRadius: 27, backgroundColor: '#0b2a17', borderWidth: 2.5, borderColor: GREEN, alignItems: 'center', justifyContent: 'center', shadowColor: GREEN, shadowOpacity: 0.7, shadowRadius: 10, elevation: 8 },
  eyes: { flexDirection: 'row', gap: 10, marginBottom: 3 },
  eye: { width: 8, height: 8, borderRadius: 4, backgroundColor: GREEN },
  smile: { width: 20, height: 10, borderBottomLeftRadius: 10, borderBottomRightRadius: 10, borderWidth: 2.5, borderTopWidth: 0, borderColor: GREEN },
});
