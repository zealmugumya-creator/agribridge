import React, { useState } from 'react';
import { Alert, Image, KeyboardAvoidingView, Platform, Pressable, ScrollView, StyleSheet, useWindowDimensions, View } from 'react-native';
import Svg, { Circle, Defs, LinearGradient, Path, Rect, Stop } from 'react-native-svg';
import { useSafeAreaInsets } from 'react-native-safe-area-context';
import { useAuth } from '../auth';
import { useGuest } from '../guest';
import { useI18n } from '../i18n';
import { BORDER, GREEN, INK, MUTED } from '../config';
import { Text, TextInput } from '../ui';

// Terraced-field skyline: layered hills with furrow lines and a low harvest sun.
function Fields({ w, h }: { w: number; h: number }) {
  const y = (f: number) => h * f;
  const hill = (base: number, amp: number, phase: number) => {
    const pts: string[] = [`M0 ${y(base)}`];
    const steps = 8;
    for (let i = 1; i <= steps; i++) {
      const x = (w / steps) * i;
      const cy = y(base) + Math.sin(i * 0.9 + phase) * amp;
      pts.push(`Q${x - w / steps / 2} ${y(base) - amp * 1.6 * Math.cos(i + phase)} ${x} ${cy}`);
    }
    pts.push(`L${w} ${h} L0 ${h} Z`);
    return pts.join(' ');
  };
  const furrows = Array.from({ length: 9 }, (_, i) => i);
  return (
    <Svg width={w} height={h} style={StyleSheet.absoluteFill}>
      <Defs>
        <LinearGradient id="sky" x1="0" y1="0" x2="0" y2="1">
          <Stop offset="0" stopColor="#04130B" />
          <Stop offset="0.55" stopColor="#0A2A18" />
          <Stop offset="1" stopColor="#12472A" />
        </LinearGradient>
        <LinearGradient id="sun" x1="0" y1="0" x2="0" y2="1">
          <Stop offset="0" stopColor="#F6C453" stopOpacity="0.95" />
          <Stop offset="1" stopColor="#F08A3C" stopOpacity="0.55" />
        </LinearGradient>
      </Defs>
      <Rect width={w} height={h} fill="url(#sky)" />
      <Circle cx={w * 0.78} cy={y(0.42)} r={w * 0.12} fill="url(#sun)" />
      <Circle cx={w * 0.78} cy={y(0.42)} r={w * 0.19} fill="#F6C453" opacity={0.07} />
      <Path d={hill(0.78, 9, 0.2)} fill="#0F3A22" />
      <Path d={hill(0.86, 10, 1.4)} fill="#13492A" />
      <Path d={hill(0.94, 7, 2.6)} fill="#17E06B" opacity={0.16} />
      {furrows.map((i) => (
        <Path key={i} d={`M${-20 + i * (w / 7)} ${h} Q${w * 0.35 + i * 14} ${y(0.95)} ${w * 0.55 + i * 24} ${y(0.84)}`} stroke="#17E06B" strokeOpacity={0.16} strokeWidth={1.2} fill="none" />
      ))}
    </Svg>
  );
}

export default function LoginScreen({ navigation }: any) {
  const { signIn, signInGoogle } = useAuth();
  const { setGuest } = useGuest();
  const { t } = useI18n();
  const insets = useSafeAreaInsets();
  const { width, height } = useWindowDimensions();
  const [form, setForm] = useState(false);
  const [showPw, setShowPw] = useState(false);
  const [email, setEmail] = useState('');
  const [pw, setPw] = useState('');
  const [busy, setBusy] = useState(false);
  const run = async (fn: () => Promise<void>) => {
    setBusy(true);
    try { await fn(); } catch (e: any) { Alert.alert('Sign-in failed', e.message || 'Try again'); }
    setBusy(false);
  };
  const heroH = Math.max(300, Math.min(height * (form ? 0.3 : 0.44), 420));

  return (
    <KeyboardAvoidingView behavior={Platform.OS === 'ios' ? 'padding' : undefined} style={{ flex: 1, backgroundColor: '#06110B' }}>
      <ScrollView contentContainerStyle={{ flexGrow: 1 }} keyboardShouldPersistTaps="handled" bounces={false}>
        <View style={{ height: heroH }}>
          <Fields w={width} h={heroH} />
          <View style={[s.brandRow, { paddingTop: insets.top + 14 }]}>
            <Image source={require('../../assets/logo.png')} style={{ width: 34, height: 40 }} resizeMode="contain" />
            <Text style={s.word} numberOfLines={1}>Agri<Text style={{ color: GREEN }}>Bridge</Text></Text>
          </View>
          <View style={s.heroCopy}>
            <Text style={s.kicker}>UGANDA'S FARM-TO-MARKET PLATFORM</Text>
            <Text style={s.h}>Fresh from the farm,{'\n'}straight to you.</Text>
          </View>
        </View>

        <View style={s.sheet}>
          <View style={s.grab} />
          {form ? (
            <View>
              <Text style={s.sheetT}>Welcome back</Text>
              <TextInput style={s.input} placeholder={t('email')} autoCapitalize="none" keyboardType="email-address" autoComplete="email" value={email} onChangeText={setEmail} />
              <View>
                <TextInput style={[s.input, { paddingRight: 64 }]} placeholder={t('password')} secureTextEntry={!showPw} value={pw} onChangeText={setPw} />
                <Text style={s.eye} onPress={() => setShowPw(!showPw)}>{showPw ? 'Hide' : 'Show'}</Text>
              </View>
              <Pressable style={[s.primary, busy && { opacity: 0.6 }]} disabled={busy} onPress={() => run(() => signIn(email, pw))}><Text style={s.primaryT}>{busy ? 'Signing in…' : t('signIn')}</Text></Pressable>
              <Text style={s.link} onPress={() => setForm(false)}>‹ Other sign-in options</Text>
            </View>
          ) : (
            <View>
              <Text style={s.sheetT}>Get started</Text>
              <Text style={s.sheetS}>Buy fresh produce, sell your harvest, and track every order.</Text>
              <Pressable style={s.primary} onPress={() => setForm(true)}><Text style={s.primaryT}>Log in</Text></Pressable>
              <Pressable style={s.secondary} onPress={() => navigation.navigate('SignUp')}><Text style={s.secondaryT}>Create a free account</Text></Pressable>
              <Pressable style={s.google} disabled={busy} onPress={() => run(signInGoogle)}>
                <View style={s.gDot}><Text style={{ color: '#4285F4', fontWeight: '800', fontSize: 15 }}>G</Text></View>
                <Text style={s.googleT}>Continue with Google</Text>
              </Pressable>
              <Text style={s.guest} onPress={() => setGuest(true)}>Just looking? <Text style={{ color: GREEN, fontWeight: '700' }}>Browse as guest →</Text></Text>
            </View>
          )}
          <View style={s.trust}>
            {['Verified farmers', 'Live district prices', 'Pay on delivery'].map((x) => (
              <View key={x} style={s.tpill}><View style={s.tdot} /><Text style={s.tt}>{x}</Text></View>
            ))}
          </View>
          <View style={{ height: insets.bottom + 8 }} />
        </View>
      </ScrollView>
    </KeyboardAvoidingView>
  );
}

const s = StyleSheet.create({
  brandRow: { position: 'absolute', top: 0, left: 22, right: 22, flexDirection: 'row', alignItems: 'center', gap: 10 },
  word: { fontSize: 22, fontWeight: '800', color: '#fff', letterSpacing: -0.3 },
  heroCopy: { position: 'absolute', left: 22, right: 22, bottom: 44 },
  kicker: { color: '#F6C453', fontSize: 11, fontWeight: '700', letterSpacing: 2 },
  h: { color: '#fff', fontSize: 28, fontWeight: '800', lineHeight: 35, marginTop: 8, letterSpacing: -0.4 },
  sheet: { flex: 1, marginTop: -28, backgroundColor: '#0A150E', borderTopLeftRadius: 30, borderTopRightRadius: 30, borderWidth: 1, borderBottomWidth: 0, borderColor: '#17301F', paddingHorizontal: 22, paddingTop: 10 },
  grab: { alignSelf: 'center', width: 40, height: 4, borderRadius: 2, backgroundColor: '#1F3A29', marginBottom: 18 },
  sheetT: { color: '#fff', fontSize: 20, fontWeight: '800' },
  sheetS: { color: MUTED, fontSize: 14, lineHeight: 20, marginTop: 4, marginBottom: 18 },
  primary: { backgroundColor: GREEN, borderRadius: 16, paddingVertical: 15, alignItems: 'center', marginTop: 16 },
  primaryT: { color: INK, fontSize: 16, fontWeight: '800' },
  secondary: { borderWidth: 1.5, borderColor: '#2B5A3D', borderRadius: 16, paddingVertical: 14, alignItems: 'center', marginTop: 12 },
  secondaryT: { color: '#fff', fontSize: 15, fontWeight: '700' },
  google: { backgroundColor: '#F4F7F5', borderRadius: 16, paddingVertical: 13, marginTop: 12, flexDirection: 'row', alignItems: 'center', justifyContent: 'center', gap: 10 },
  gDot: { width: 24, height: 24, borderRadius: 12, backgroundColor: '#fff', alignItems: 'center', justifyContent: 'center' },
  googleT: { color: '#1B2A22', fontSize: 15, fontWeight: '700' },
  guest: { color: MUTED, textAlign: 'center', fontSize: 14, marginTop: 18 },
  link: { color: MUTED, textAlign: 'center', fontSize: 14, marginTop: 16 },
  input: { backgroundColor: '#0E1C14', borderRadius: 14, borderWidth: 1, borderColor: BORDER, paddingHorizontal: 16, paddingVertical: 14, fontSize: 15, marginTop: 12 },
  eye: { position: 'absolute', right: 16, top: 27, color: GREEN, fontWeight: '700', fontSize: 13 },
  trust: { flexDirection: 'row', flexWrap: 'wrap', justifyContent: 'center', gap: 8, marginTop: 22 },
  tpill: { flexDirection: 'row', alignItems: 'center', gap: 6, borderRadius: 20, backgroundColor: '#0E2218', paddingHorizontal: 11, paddingVertical: 6 },
  tdot: { width: 6, height: 6, borderRadius: 3, backgroundColor: GREEN },
  tt: { color: '#A8C4B3', fontSize: 11.5, fontWeight: '600' },
});
