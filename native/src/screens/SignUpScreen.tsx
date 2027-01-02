import React, { useEffect, useState } from 'react';
import { Alert, Linking, Pressable, ScrollView, StyleSheet, View } from 'react-native';
import { Text, TextInput } from '../ui';
import { legalForRole, LegalDoc } from '../api';
import { useAuth } from '../auth';
import { Button } from '../ui';
import { GREEN, WEBSITE } from '../config';

const ROLES = [
  ['farmer', 'Farmer'],
  ['vendor', 'Buyer / Vendor'],
  ['hotel', 'Hotel / Restaurant'],
  ['exporter', 'Exporter'],
];

export default function SignUpScreen({ navigation }: any) {
  const { signUp } = useAuth();
  const [role, setRole] = useState('farmer');
  const [f, setF] = useState({ name: '', email: '', phone: '', district: '', pw: '', pw2: '' });
  const [agree, setAgree] = useState(false);
  const [docs, setDocs] = useState<LegalDoc[]>([]);
  const [versions, setVersions] = useState<Record<string, string>>({});
  const [busy, setBusy] = useState(false);
  const set = (k: keyof typeof f) => (v: string) => setF((o) => ({ ...o, [k]: v }));

  useEffect(() => {
    legalForRole(role).then((r) => { setDocs(r.docs); setVersions(r.versions); }).catch(() => { setDocs([]); setVersions({}); });
  }, [role]);

  const submit = async () => {
    const phone = f.phone.replace(/[^\d+]/g, '');
    if (f.name.trim().length < 2) return Alert.alert('Name', 'Enter your full name.');
    if (!/^\S+@\S+\.\S+$/.test(f.email.trim())) return Alert.alert('Email', 'Enter a valid email.');
    if (phone.replace(/\D/g, '').length < 9) return Alert.alert('Phone', 'Enter your phone number, e.g. +256771234567.');
    if (f.pw.length < 6) return Alert.alert('Password', 'Use at least 6 characters.');
    if (f.pw !== f.pw2) return Alert.alert('Password', 'The two passwords do not match.');
    if (!agree) return Alert.alert('Terms', 'Please agree to the Terms of Use and Privacy Policy.');
    if (!Object.keys(versions).length) return Alert.alert('Terms', 'We could not load the latest terms. Check your connection and try again.');
    setBusy(true);
    try {
      const r = await signUp({ name: f.name.trim(), email: f.email, phone, password: f.pw, role, district: f.district.trim(), versions });
      Alert.alert(r.needsConfirm ? 'Check your email' : 'Welcome to AgriBridge', r.needsConfirm ? 'We sent a confirmation link. Open it, then sign in.' : 'Your account is ready.');
      if (r.needsConfirm) navigation.goBack();
    } catch (e: any) {
      Alert.alert('Could not create account', e.message);
    }
    setBusy(false);
  };

  return (
    <ScrollView style={{ backgroundColor: '#050B08' }} contentContainerStyle={{ padding: 20 }} keyboardShouldPersistTaps="handled">
      <Text style={s.h}>I am a…</Text>
      <View style={s.roles}>
        {ROLES.map(([k, l]) => (
          <Pressable key={k} style={[s.role, role === k && s.roleOn]} onPress={() => setRole(k)}>
            <Text style={[s.roleT, role === k && { color: '#032410' }]}>{l}</Text>
          </Pressable>
        ))}
      </View>
      <TextInput style={s.in} placeholder="Full name" value={f.name} onChangeText={set('name')} />
      <TextInput style={s.in} placeholder="Email" autoCapitalize="none" keyboardType="email-address" value={f.email} onChangeText={set('email')} />
      <TextInput style={s.in} placeholder="Phone (+256…)" keyboardType="phone-pad" value={f.phone} onChangeText={set('phone')} />
      <TextInput style={s.in} placeholder="District" value={f.district} onChangeText={set('district')} />
      <TextInput style={s.in} placeholder="Password" secureTextEntry value={f.pw} onChangeText={set('pw')} />
      <TextInput style={s.in} placeholder="Confirm password" secureTextEntry value={f.pw2} onChangeText={set('pw2')} />
      <Pressable style={s.agree} onPress={() => setAgree(!agree)}>
        <Text style={s.box}>{agree ? '☑' : '☐'}</Text>
        <Text style={{ flex: 1 }}>I agree to the terms below and confirm I have read the Privacy Policy.</Text>
      </Pressable>
      {docs.map((d) => (
        <Text key={d.doc_type} style={s.doc} onPress={() => Linking.openURL(WEBSITE + '/' + d.versioned_url)}>
          {d.title} (v{d.version})
        </Text>
      ))}
      <View style={{ height: 14 }} />
      <Button title="Create account" busy={busy} onPress={submit} />
    </ScrollView>
  );
}

const s = StyleSheet.create({
  h: { fontWeight: '700', fontSize: 16, marginBottom: 8 },
  roles: { flexDirection: 'row', flexWrap: 'wrap', gap: 8, marginBottom: 14 },
  role: { borderWidth: 1.5, borderColor: GREEN, borderRadius: 20, paddingVertical: 8, paddingHorizontal: 14 },
  roleOn: { backgroundColor: GREEN },
  roleT: { color: GREEN, fontWeight: '600' },
  in: { backgroundColor: '#0e1a13', borderRadius: 12, borderWidth: 1, borderColor: '#1c3a28', padding: 14, fontSize: 16, marginBottom: 10 },
  agree: { flexDirection: 'row', alignItems: 'flex-start', gap: 8, marginTop: 6 },
  box: { fontSize: 22, color: GREEN },
  doc: { color: GREEN, textDecorationLine: 'underline', marginTop: 6, marginLeft: 30 },
});
