import React from 'react';
import { Alert, Image, Linking, Pressable, ScrollView, StyleSheet, View } from 'react-native';
import { useFocusEffect } from '@react-navigation/native';
import { getMyOrders } from '../api';
import { useAuth } from '../auth';
import { BG, BORDER, GREEN, MUTED, WEBSITE } from '../config';
import { HEAD, Text, ugx } from '../ui';

type Row = { ic: string; label: string; sub?: string; go?: string; url?: string; tag?: string; color?: string; onPress?: () => void };

export default function MoreScreen({ navigation }: any) {
  const { session, role, signOut } = useAuth();
  const user: any = session?.user;
  const meta = user?.user_metadata || {};
  const farmer = role === 'farmer';
  const [stats, setStats] = React.useState<{ n: string; spent: string; farmers: string }>({ n: '–', spent: '–', farmers: '–' });
  useFocusEffect(React.useCallback(() => {
    if (!session || farmer) return;
    getMyOrders().then((o) => {
      const paid = o.filter((x) => x.status !== 'cancelled');
      setStats({ n: String(o.length), spent: ugx(paid.reduce((a, x) => a + Number(x.total_price ?? x.total_amount ?? 0), 0)).replace('UGX ', ''), farmers: String(o.length ? Math.max(1, new Set(o.map((x: any) => x.farmer_id).filter(Boolean)).size) : 0) });
    }).catch(() => {});
  }, [session, farmer]));

  const out = () => Alert.alert('Sign out?', '', [{ text: 'Cancel' }, { text: 'Sign out', onPress: signOut }]);
  const legal = (p: string) => Linking.openURL(`${WEBSITE}/legal/${p}.html`).catch(() => {});

  const shopping: Row[] = [{ ic: '📦', label: 'My Orders', go: 'Orders' }, { ic: '🚚', label: 'Track Delivery', go: 'Track' }, { ic: '🛒', label: 'My Cart', go: 'Cart' }];
  if (role === 'transporter') shopping.push({ ic: '🚛', label: 'Jobs', go: 'Jobs' }, { ic: '📍', label: 'My deliveries', go: 'MyDeliveries' }, { ic: '💰', label: 'Earnings', go: 'Earnings' });
  if (role === 'supplier') shopping.push({ ic: '🧰', label: 'My products', go: 'Products' });
  const explore: Row[] = [
    { ic: '🌿', label: 'Crops', go: 'Crops' }, { ic: '🐄', label: 'Animals', go: 'Animals' }, { ic: '🏪', label: 'Supply', go: 'Supply' },
    { ic: '🩺', label: 'AI Doctor', go: 'Doctor' }, { ic: '🎓', label: 'Learn', go: 'Learn' }, { ic: '🌱', label: 'Community', go: 'Community' },
    { ic: '💰', label: 'Finance', go: 'Finance' }, { ic: '🏢', label: 'B2B', go: 'B2B' }, { ic: '❄️', label: 'Cold Chain', go: 'ColdChain' },
    { ic: '🌍', label: 'Export', go: 'Export' }, { ic: '📱', label: 'USSD', go: 'Ussd' }, { ic: '💡', label: 'About', go: 'About' },
  ];
  const account: Row[] = [
    { ic: '⚙️', label: 'Settings', go: 'Account' }, { ic: '💡', label: 'Help & Support', go: 'Contact' }, { ic: '🌐', label: 'Language', go: 'Account' },
    { ic: '📲', label: 'App Installed ✓', tag: 'FREE' },
  ];
  const legals: Row[] = [{ ic: '🔒', label: 'Privacy Policy', onPress: () => legal('privacy-policy') }, { ic: '📄', label: 'Terms & Conditions', onPress: () => legal('terms-of-use') }, { ic: '📖', label: 'Legal Centre', onPress: () => legal('index') }];

  if (!session) {
    return (
      <ScrollView style={{ flex: 1, backgroundColor: BG }} contentContainerStyle={{ padding: 16, paddingBottom: 140 }}>
        <Text style={s.name}>Welcome to AgriBridge</Text>
        <Pressable style={s.login} onPress={() => navigation.navigate('Login')}><Text style={{ color: '#032410', fontWeight: '800', fontSize: 17 }}>Log in or join free</Text></Pressable>
        <Group title="EXPLORE" rows={explore} nav={navigation} />
        <Group title="LEGAL" rows={legals} nav={navigation} />
      </ScrollView>
    );
  }

  if (farmer) {
    const f: Row[] = [
      { ic: '📞', label: 'Phone number', sub: meta.phone || user?.phone || 'Not set', go: 'Account' },
      { ic: '📍', label: 'District', sub: meta.district || 'Not set', go: 'Account' },
    ];
    return (
      <ScrollView style={{ flex: 1, backgroundColor: BG }} contentContainerStyle={{ paddingBottom: 140 }}>
        <View style={{ alignItems: 'center', paddingVertical: 28, backgroundColor: '#07170e' }}>
          <Avatar uri={meta.avatar_url} onPress={() => navigation.navigate('Account')} />
          <Text style={s.name}>{meta.full_name || user?.email}</Text>
          <Text style={{ color: MUTED, marginTop: 6 }}>Not verified yet</Text>
        </View>
        <Section t="MY DETAILS" /><Flat rows={[{ ic: '👤', label: 'Full name', sub: meta.full_name || '—', go: 'Account' }, ...f]} nav={navigation} />
        <Section t="FARM DETAILS" /><Flat rows={[{ ic: '⏳', label: 'Verification', sub: 'Not verified yet', go: 'Account' }]} nav={navigation} />
        <Section t="EXPLORE" /><Flat rows={explore} nav={navigation} />
        <Section t="ACCOUNT" /><Flat rows={[{ ic: '⚙️', label: 'Language & Account', go: 'Account' }, { ic: '💡', label: 'Help & support', go: 'Contact' }, ...legals]} nav={navigation} />
        <Flat rows={[{ ic: '🚪', label: 'Log out', color: '#ff5a5a', onPress: out }]} nav={navigation} />
      </ScrollView>
    );
  }

  return (
    <ScrollView style={{ flex: 1, backgroundColor: BG }} contentContainerStyle={{ paddingBottom: 150 }}>
      <View style={{ padding: 16, paddingTop: 26, backgroundColor: '#07170e', borderBottomWidth: 1, borderBottomColor: BORDER }}>
        <Text style={{ fontSize: 32, fontWeight: '800', color: '#fff' }}>My Account</Text>
      </View>
      <View style={{ padding: 16 }}>
      <View style={{ alignItems: 'center', marginTop: 8 }}>
        <Avatar uri={meta.avatar_url} name={meta.full_name || user?.email} onPress={() => navigation.navigate('Account')} pencil />
        <Text style={s.name}>{meta.full_name || user?.email}</Text>
        <Text style={{ color: MUTED, marginTop: 2, fontSize: 16 }}>{user?.email}</Text>
        <View style={s.verified}><Text style={{ color: GREEN, fontWeight: '700' }}>✅ Verified Account</Text></View>
      </View>
      <View style={s.stats}>
        {[['Orders', stats.n], ['Total Spent', stats.spent], ['Farmers Supported', stats.farmers]].map(([l, v]) => (
          <View key={l} style={{ flex: 1, alignItems: 'center' }}><Text style={{ color: GREEN, fontSize: 22, fontWeight: '800' }}>{v}</Text><Text style={{ color: MUTED, textAlign: 'center', fontSize: 15, marginTop: 4 }}>{l}</Text></View>
        ))}
      </View>
      <Group title="SHOPPING" rows={shopping} nav={navigation} />
      <Group title="EXPLORE" rows={explore} nav={navigation} />
      <Group title="ACCOUNT" rows={account} nav={navigation} />
      <Group title="LEGAL" rows={legals} nav={navigation} />
      <Pressable style={s.signout} onPress={out}><Text style={{ color: '#ff4d3a', fontWeight: '800', fontSize: 19 }}>Sign Out</Text></Pressable>
      </View>
    </ScrollView>
  );
}

function Avatar({ uri, onPress, pencil, name }: { uri?: string; onPress: () => void; pencil?: boolean; name?: string }) {
  return (
    <Pressable onPress={onPress}>
      {uri ? <Image source={{ uri }} style={s.avatar} /> : <View style={[s.avatar, { backgroundColor: '#0c2a1a', alignItems: 'center', justifyContent: 'center' }]}><Text style={{ fontSize: 52, color: '#EAF4EC' }}>{String(name || '?').charAt(0).toUpperCase()}</Text></View>}
      <View style={s.cam}><Text style={{ fontSize: 16 }}>{pencil ? '✏️' : '📷'}</Text></View>
    </Pressable>
  );
}
const Section = ({ t }: { t: string }) => <Text style={s.section}>{t}</Text>;
function RowView({ r, nav, last, flat }: { r: Row; nav: any; last: boolean; flat?: boolean }) {
  const press = r.onPress || (r.go ? () => nav.navigate(r.go) : r.tag ? undefined : undefined);
  return (
    <Pressable onPress={press} style={[flat ? s.flatRow : s.row, !last && { borderBottomWidth: 1, borderBottomColor: BORDER }]}>
      <View style={s.ic}><Text style={{ fontSize: 24 }}>{r.ic}</Text></View>
      <View style={{ flex: 1 }}>
        <Text style={[s.rl, r.color ? { color: r.color } : null]}>{r.label}</Text>
        {r.sub ? <Text style={{ color: MUTED, fontSize: 16, marginTop: 2 }}>{r.sub}</Text> : null}
      </View>
      {r.tag ? <View style={s.free}><Text style={{ color: GREEN, fontWeight: '700', fontSize: 13 }}>{r.tag}</Text></View> : null}
      {!r.color && (press || r.tag) ? <Text style={{ color: MUTED, fontSize: 22, marginLeft: 8 }}>›</Text> : null}
    </Pressable>
  );
}
function Group({ title, rows, nav }: { title: string; rows: Row[]; nav: any }) {
  return (<><Section t={title} /><View style={s.group}>{rows.map((r, i) => <RowView key={r.label + i} r={r} nav={nav} last={i === rows.length - 1} />)}</View></>);
}
function Flat({ rows, nav }: { rows: Row[]; nav: any }) {
  return <View style={{ borderTopWidth: 1, borderBottomWidth: 1, borderColor: BORDER }}>{rows.map((r, i) => <RowView key={r.label + i} r={r} nav={nav} last={i === rows.length - 1} flat />)}</View>;
}

const s = StyleSheet.create({
  avatar: { width: 112, height: 112, borderRadius: 56, borderWidth: 3, borderColor: GREEN },
  cam: { position: 'absolute', right: 0, bottom: 4, width: 34, height: 34, borderRadius: 17, backgroundColor: GREEN, alignItems: 'center', justifyContent: 'center', borderWidth: 3, borderColor: BG },
  name: { fontFamily: HEAD, fontSize: 25, color: '#fff', marginTop: 14, textAlign: 'center' },
  verified: { borderWidth: 1, borderColor: '#1f6b3f', backgroundColor: '#0c2216', borderRadius: 20, paddingHorizontal: 14, paddingVertical: 7, marginTop: 12 },
  stats: { flexDirection: 'row', borderWidth: 1, borderColor: BORDER, borderRadius: 24, paddingVertical: 24, marginTop: 24, backgroundColor: '#0a120d' },
  section: { color: MUTED, fontWeight: '800', letterSpacing: 1.2, fontSize: 15, marginTop: 28, marginBottom: 12, paddingHorizontal: 4 },
  group: { borderWidth: 1, borderColor: BORDER, borderRadius: 26, backgroundColor: '#0c150f', overflow: 'hidden' },
  row: { flexDirection: 'row', alignItems: 'center', paddingVertical: 20, paddingHorizontal: 18, gap: 14 },
  flatRow: { flexDirection: 'row', alignItems: 'center', paddingVertical: 20, paddingHorizontal: 22, gap: 18 },
  ic: { width: 48, alignItems: 'center' },
  rl: { fontSize: 19, fontWeight: '700', color: '#fff' },
  free: { backgroundColor: '#0f3a22', borderRadius: 12, paddingHorizontal: 14, paddingVertical: 6 },
  signout: { borderWidth: 1.5, borderColor: '#7a2a22', backgroundColor: '#1a0c0a', borderRadius: 22, paddingVertical: 22, alignItems: 'center', marginTop: 26 },
  login: { backgroundColor: '#17e06b', borderRadius: 16, paddingVertical: 16, alignItems: 'center', marginTop: 16 },
});
