import React, { useState } from 'react';
import { Alert, Linking, KeyboardAvoidingView, Platform, StyleSheet, Text, TextInput, View } from 'react-native';
import { useAuth } from '../auth';
import { Button } from '../ui';
import { DARK, WEBSITE } from '../config';

export default function LoginScreen() {
  const { signIn, signInGoogle } = useAuth();
  const [email, setEmail] = useState('');
  const [pw, setPw] = useState('');
  const [busy, setBusy] = useState(false);

  const run = async (fn: () => Promise<void>) => {
    setBusy(true);
    try { await fn(); } catch (e: any) { Alert.alert('Sign-in failed', e.message || 'Try again'); }
    setBusy(false);
  };

  return (
    <KeyboardAvoidingView behavior={Platform.OS === 'ios' ? 'padding' : undefined} style={s.wrap}>
      <Text style={s.logo}>AgriBridge</Text>
      <Text style={s.tag}>Fresh from Ugandan farms</Text>
      <TextInput style={s.input} placeholder="Email" autoCapitalize="none" keyboardType="email-address" value={email} onChangeText={setEmail} />
      <TextInput style={s.input} placeholder="Password" secureTextEntry value={pw} onChangeText={setPw} />
      <Button title="Sign in" busy={busy} onPress={() => run(() => signIn(email, pw))} />
      <View style={{ height: 12 }} />
      <Button title="Continue with Google" kind="ghost" disabled={busy} onPress={() => run(signInGoogle)} />
      <Text style={s.link} onPress={() => Linking.openURL(WEBSITE)}>New here? Create an account on agribrige.com</Text>
    </KeyboardAvoidingView>
  );
}

const s = StyleSheet.create({
  wrap: { flex: 1, justifyContent: 'center', padding: 24, backgroundColor: '#F4FAF5' },
  logo: { fontSize: 34, fontWeight: '800', color: DARK, textAlign: 'center' },
  tag: { textAlign: 'center', color: '#4a6b55', marginBottom: 28, marginTop: 4 },
  input: { backgroundColor: '#fff', borderRadius: 12, borderWidth: 1, borderColor: '#cfe3d4', padding: 14, fontSize: 16, marginBottom: 12 },
  link: { textAlign: 'center', color: '#1B7F3B', marginTop: 20, textDecorationLine: 'underline' },
});
