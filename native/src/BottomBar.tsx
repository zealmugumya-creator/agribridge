import React from 'react';
import { Alert, Pressable, StyleSheet, View } from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';
import { BORDER, GREEN, MUTED } from './config';
import { Text } from './ui';

const ITEMS: Record<string, [string, string]> = { Home: ['🏠', 'Home'], Market: ['🛒', 'Market'], Prices: ['📊', 'Prices'], More: ['☰', 'More'] };

// Same five-slot bar as the website: Home, Market, AI orb, Prices, More.
export default function BottomBar({ state, navigation }: any) {
  const insets = useSafeAreaInsets();
  const current = state.routes[state.index]?.name;
  const item = (name: string) => {
    const [ic, label] = ITEMS[name];
    const on = current === name;
    return (
      <Pressable key={name} style={s.item} onPress={() => navigation.navigate(name)}>
        <Text style={[s.ic, !on && { opacity: 0.65 }]}>{ic}</Text>
        <Text style={[s.lbl, { color: on ? GREEN : MUTED }]}>{label}</Text>
      </Pressable>
    );
  };
  return (
    <View style={[s.bar, { paddingBottom: insets.bottom }]}>
      {item('Home')}{item('Market')}
      <Pressable style={s.orbWrap} onPress={() => Alert.alert('AgriBridge Assistant', 'The AI assistant is coming to the app soon. You can use it on the website for now.')}>
        <View style={s.orb}>
          <View style={s.eyes}><View style={s.eye} /><View style={s.eye} /></View>
          <View style={s.smile} />
        </View>
      </Pressable>
      {item('Prices')}{item('More')}
    </View>
  );
}

const s = StyleSheet.create({
  bar: { flexDirection: 'row', alignItems: 'flex-end', justifyContent: 'space-around', backgroundColor: '#060f09', borderTopWidth: 1, borderTopColor: BORDER, minHeight: 64 },
  item: { flex: 1, alignItems: 'center', justifyContent: 'center', paddingVertical: 8, gap: 3 },
  ic: { fontSize: 20 },
  lbl: { fontSize: 10.5, fontWeight: '600' },
  orbWrap: { marginBottom: 14, alignItems: 'center' },
  orb: { width: 54, height: 54, borderRadius: 27, backgroundColor: '#0b2a17', borderWidth: 2.5, borderColor: GREEN, alignItems: 'center', justifyContent: 'center', shadowColor: GREEN, shadowOpacity: 0.7, shadowRadius: 10, elevation: 8 },
  eyes: { flexDirection: 'row', gap: 10, marginBottom: 3 },
  eye: { width: 8, height: 8, borderRadius: 4, backgroundColor: GREEN },
  smile: { width: 20, height: 10, borderBottomLeftRadius: 10, borderBottomRightRadius: 10, borderWidth: 2.5, borderTopWidth: 0, borderColor: GREEN },
});
