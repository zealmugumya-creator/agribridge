import React from 'react';
import { Alert, Pressable, ScrollView, StyleSheet, View } from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';
import { useAuth } from '../auth';
import { BG, BORDER, CARD, GREEN, INK, MUTED } from '../config';
import { Text } from '../ui';

type Item = { ic: string; label: string; sub: string; go: string };

export default function MoreScreen({ navigation }: any) {
  const { session, role, signOut } = useAuth();
  const user: any = session?.user;
  const name: string = user?.user_metadata?.full_name || user?.email || '';

  const mine: Item[] = [
    { ic: '🛒', label: 'Cart', sub: 'Items you are buying', go: 'Cart' },
    { ic: '📦', label: 'Orders', sub: 'Your orders and receipts', go: 'Orders' },
    { ic: '🚚', label: 'Track', sub: 'Follow a delivery', go: 'Track' },
    { ic: '🔔', label: 'Alerts', sub: 'Price and order alerts', go: 'Alerts' },
  ];
  if (role === 'farmer') mine.push({ ic: '🌾', label: 'My produce', sub: 'Your listings', go: 'Sell' }, { ic: '📥', label: 'Received', sub: 'Orders to fulfil', go: 'Received' });
  if (role === 'transporter') mine.push({ ic: '🚛', label: 'Jobs', sub: 'Open deliveries', go: 'Jobs' }, { ic: '📍', label: 'My deliveries', sub: 'In progress', go: 'MyDeliveries' }, { ic: '💰', label: 'Earnings', sub: 'What you earned', go: 'Earnings' });
  if (role === 'supplier') mine.push({ ic: '🧰', label: 'My products', sub: 'Your supplies', go: 'Products' });

  const groups: { title: string; items: Item[] }[] = [
    { title: 'My activity', items: mine },
    { title: 'Buy', items: [
      { ic: '🐄', label: 'Animals', sub: 'Cattle, goats, poultry', go: 'Animals' },
      { ic: '🏪', label: 'Supply', sub: 'Seeds, feed, tools', go: 'Supply' },
      { ic: '🏢', label: 'B2B', sub: 'Bulk and business orders', go: 'B2B' },
    ] },
    { title: 'Farm tools', items: [
      { ic: '🌿', label: 'Crops', sub: 'Guides and calendar', go: 'Crops' },
      { ic: '🩺', label: 'AI Doctor', sub: 'Diagnose crops and animals', go: 'Doctor' },
      { ic: '🎓', label: 'Learn', sub: 'Training videos', go: 'Learn' },
      { ic: '🌱', label: 'Community', sub: 'Talk to other farmers', go: 'Community' },
    ] },
    { title: 'Grow your business', items: [
      { ic: '💰', label: 'Finance', sub: 'Loans and advances', go: 'Finance' },
      { ic: '❄️', label: 'Cold Chain', sub: 'Storage and transport', go: 'ColdChain' },
      { ic: '🌍', label: 'Export', sub: 'Certificates and buyers', go: 'Export' },
      { ic: '📱', label: 'USSD', sub: 'Use *789# on any phone', go: 'Ussd' },
    ] },
    { title: 'Help', items: [
      { ic: '💡', label: 'About', sub: 'Our story and FAQ', go: 'About' },
      { ic: '✉️', label: 'Contact', sub: 'Message or WhatsApp us', go: 'Contact' },
    ] },
  ];

  return (
    <SafeAreaView style={{ flex: 1, backgroundColor: BG }} edges={['top']}>
      <ScrollView contentContainerStyle={{ padding: 16, paddingBottom: 30 }}>
        <Pressable style={s.me} onPress={() => navigation.navigate(session ? 'Account' : 'Login')}>
          <View style={s.avatar}><Text style={{ fontSize: 22 }}>{session ? '🙂' : '👤'}</Text></View>
          <View style={{ flex: 1 }}>
            <Text style={s.meName} numberOfLines={1}>{session ? name : 'Welcome to AgriBridge'}</Text>
            <Text style={s.meSub}>{session ? `${['farmer','transporter','supplier'].includes(role) ? role : 'buyer'} account · tap to manage` : 'Log in or join free'}</Text>
          </View>
          <Text style={{ color: GREEN, fontSize: 22 }}>›</Text>
        </Pressable>

        {groups.map((g) => (
          <View key={g.title}>
            <Text style={s.sec}>{g.title}</Text>
            <View style={s.grid}>
              {g.items.map((i) => (
                <Pressable key={i.label} style={({ pressed }) => [s.cell, pressed && { opacity: 0.7 }]} onPress={() => navigation.navigate(i.go)}>
                  <Text style={{ fontSize: 26 }}>{i.ic}</Text>
                  <Text style={s.lbl} numberOfLines={1}>{i.label}</Text>
                  <Text style={s.sub} numberOfLines={2}>{i.sub}</Text>
                </Pressable>
              ))}
            </View>
          </View>
        ))}

        {session && (
          <Pressable style={s.out} onPress={() => Alert.alert('Sign out?', '', [{ text: 'Cancel' }, { text: 'Sign out', onPress: signOut }])}>
            <Text style={{ color: '#ff6b6b', fontWeight: '700' }}>Sign out</Text>
          </Pressable>
        )}
        <Text style={s.ver}>AgriBridge · Farm to table, Uganda</Text>
      </ScrollView>
    </SafeAreaView>
  );
}

const s = StyleSheet.create({
  me: { flexDirection: 'row', alignItems: 'center', gap: 12, backgroundColor: CARD, borderWidth: 1, borderColor: GREEN + '55', borderRadius: 18, padding: 14, marginBottom: 4 },
  avatar: { width: 46, height: 46, borderRadius: 23, backgroundColor: '#12301f', alignItems: 'center', justifyContent: 'center' },
  meName: { fontSize: 16, fontWeight: '800', color: '#fff' },
  meSub: { fontSize: 12, color: MUTED, marginTop: 2, textTransform: 'capitalize' },
  sec: { fontSize: 13, fontWeight: '800', color: GREEN, marginTop: 20, marginBottom: 8, letterSpacing: 0.6, textTransform: 'uppercase' },
  grid: { flexDirection: 'row', flexWrap: 'wrap', gap: 10 },
  cell: { width: '48%', backgroundColor: CARD, borderWidth: 1, borderColor: BORDER, borderRadius: 16, padding: 14, minHeight: 104 },
  lbl: { fontSize: 14.5, fontWeight: '800', color: '#fff', marginTop: 8 },
  sub: { fontSize: 11.5, color: MUTED, marginTop: 2, lineHeight: 15 },
  out: { marginTop: 24, borderWidth: 1, borderColor: '#ff6b6b66', borderRadius: 14, paddingVertical: 12, alignItems: 'center' },
  ver: { textAlign: 'center', color: MUTED, fontSize: 11, marginTop: 18 },
});
