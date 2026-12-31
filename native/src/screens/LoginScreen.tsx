import React, { useState } from 'react';
import { Alert, Image, KeyboardAvoidingView, Platform, Pressable, ScrollView, StyleSheet, View } from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';
import { useAuth } from '../auth';
import { useGuest } from '../guest';
import { useI18n } from '../i18n';
import { BORDER, GREEN, INK, MUTED } from '../config';
import { HEAD, Text, TextInput } from '../ui';

export default function LoginScreen({ navigation }: any) {
  const { signIn, signInGoogle, session } = useAuth();
  const { setGuest } = useGuest();
  const { t } = useI18n();
  const insets = useSafeAreaInsets();
  const [form, setForm] = useState(false);
  const [email, setEmail] = useState('');
  const [pw, setPw] = useState('');
  const [busy, setBusy] = useState(false);
  const run = async (fn: () => Promise<void>) => {
    setBusy(true);
    try { await fn(); } catch (e: any) { Alert.alert('Sign-in failed', e.message || 'Try again'); }
    setBusy(false);
  };
  return (
    <KeyboardAvoidingView behavior={Platform.OS === 'ios' ? 'padding' : undefined} style={{ flex: 1, backgroundColor: '#07140c' }}>
      <ScrollView contentContainerStyle={{ flexGrow: 1, alignItems: 'center', padding: 28, paddingTop: insets.top + 40, paddingBottom: insets.bottom + 30 }} keyboardShouldPersistTaps="handled">
        <Image source={require('../../assets/logo.png')} style={{ width: 130, height: 150 }} resizeMode="contain" />
        <Text style={s.brand} numberOfLines={1} adjustsFontSizeToFit>AgriBridge</Text>
        <Text style={s.tag}>FARM · TRADE · GROW</Text>
        <Text style={s.h}>Uganda's Live{'\n'}Farm-to-Market Platform</Text>
        <Text style={s.p}>Connect directly with verified farmers, wholesale buyers, and suppliers. Real prices. Zero middlemen.</Text>
        <View style={s.chips}>{['✓ Verified Farmers', '📍 Live District Prices', '📱 Mobile Money Escrow'].map((c) => <View key={c} style={s.chip}><Text style={{ color: GREEN, fontWeight: '700', fontSize: 13 }}>{c}</Text></View>)}</View>

        {form ? (
          <View style={{ width: '100%', marginTop: 28 }}>
            <TextInput style={s.input} placeholder={t('email')} autoCapitalize="none" keyboardType="email-address" value={email} onChangeText={setEmail} />
            <TextInput style={s.input} placeholder={t('password')} secureTextEntry value={pw} onChangeText={setPw} />
            <Pressable style={[s.primary, busy && { opacity: 0.6 }]} disabled={busy} onPress={() => run(() => signIn(email, pw))}><Text style={s.primaryT}>{busy ? 'Signing in…' : t('signIn')}</Text></Pressable>
            <Text style={s.guest} onPress={() => setForm(false)}>‹ Back</Text>
          </View>
        ) : (
          <View style={{ width: '100%', marginTop: 34, gap: 14 }}>
            <Pressable style={s.primary} onPress={() => setForm(true)}><Text style={s.primaryT}>Log In to AgriBridge</Text></Pressable>
            <Pressable style={s.outline} onPress={() => navigation.navigate('SignUp')}><Text style={s.outT}>Create Free Account</Text></Pressable>
            <Pressable style={[s.outline, { backgroundColor: '#0e1a13' }]} disabled={busy} onPress={() => run(signInGoogle)}><Text style={s.outT}><Text style={{ color: '#4285F4', fontWeight: '800' }}>G</Text>   Continue with Google</Text></Pressable>
            <Text style={s.guest}>Just checking prices? <Text style={{ textDecorationLine: 'underline', color: '#EAF4EC' }} onPress={() => setGuest(true)}>Browse as Guest →</Text></Text>
          </View>
        )}
      </ScrollView>
    </KeyboardAvoidingView>
  );
}
const s = StyleSheet.create({
  brand: { fontFamily: HEAD, fontSize: 32, color: '#fff', marginTop: 10 },
  tag: { color: GREEN, letterSpacing: 4, fontSize: 14, fontWeight: '600', marginTop: 8 },
  h: { fontSize: 24, fontWeight: '800', color: '#fff', textAlign: 'center', marginTop: 34, lineHeight: 32 },
  p: { color: MUTED, fontSize: 15, textAlign: 'center', marginTop: 14, lineHeight: 23 },
  chips: { flexDirection: 'row', flexWrap: 'wrap', justifyContent: 'center', gap: 10, marginTop: 22 },
  chip: { borderWidth: 1, borderColor: '#1f6b3f', backgroundColor: '#0b2416', borderRadius: 24, paddingHorizontal: 16, paddingVertical: 10 },
  primary: { backgroundColor: '#17e06b', borderRadius: 22, paddingVertical: 21, alignItems: 'center' },
  primaryT: { color: INK, fontSize: 20, fontWeight: '800' },
  outline: { borderWidth: 1.5, borderColor: '#2a4a38', borderRadius: 22, paddingVertical: 21, alignItems: 'center' },
  outT: { color: '#fff', fontSize: 20, fontWeight: '700' },
  guest: { color: MUTED, textAlign: 'center', fontSize: 17, marginTop: 12 },
  input: { backgroundColor: '#0e1a13', borderRadius: 16, borderWidth: 1, borderColor: BORDER, padding: 16, fontSize: 17, marginBottom: 12 },
});
