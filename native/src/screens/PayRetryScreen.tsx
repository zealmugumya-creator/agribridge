import React, { useEffect, useState } from 'react';
import * as WebBrowser from 'expo-web-browser';
import { Alert, Pressable, ScrollView, StyleSheet } from 'react-native';
import { Text, TextInput } from '../ui';
import { getProviders, startMomo } from '../api';
import { useAuth } from '../auth';
import { Button, ugx } from '../ui';
import { GREEN } from '../config';

type Method = 'momo' | 'airtel' | 'card';
const LABEL: Record<Method, string> = { momo: 'MTN Mobile Money', airtel: 'Airtel Money', card: 'Card (secure page)' };

// Pay for an order that was saved but not paid (declined, timed out, or the app was closed).
// The server works out the amount from the saved order, so this screen cannot underpay.
export default function PayRetryScreen({ route, navigation }: any) {
  const { orderRef, amount } = route.params as { orderRef: string; amount: number };
  const { session } = useAuth();
  const [method, setMethod] = useState<Method>('momo');
  const [phone, setPhone] = useState('');
  const [prov, setProv] = useState<Record<string, boolean>>({});
  const [busy, setBusy] = useState(false);

  useEffect(() => { getProviders().then((r) => setProv(r.providers || {})).catch(() => {}); }, []);

  const pay = async () => {
    if (method !== 'card' && phone.replace(/\D/g, '').length < 9) return Alert.alert('Phone number', 'Enter the mobile money number to charge.');
    setBusy(true);
    try {
      const provider = method === 'card'
        ? (prov.pesapal ? 'pesapal' : 'flutterwave')
        : method === 'momo'
          ? (prov.mtn_momo_direct ? 'mtn_momo_direct' : 'flw_momo_mtn')
          : (prov.airtel_momo_direct ? 'airtel_momo_direct' : 'flw_momo_airtel');
      const r = await startMomo(provider, orderRef, Number(amount) || 1, phone.trim(), session?.user.email || '');
      if (!r.ok) {
        Alert.alert('Payment not started', r.error || 'Could not start the payment. Try again, or choose cash on a new order.');
      } else if (method === 'card' && r.link) {
        await WebBrowser.openBrowserAsync(r.link);
        navigation.replace('PayWait', { orderRef, message: 'Complete the card payment, then wait here for confirmation.' });
      } else {
        navigation.replace('PayWait', { orderRef, message: r.message });
      }
    } catch (e: any) {
      Alert.alert('Payment not started', e.message);
    }
    setBusy(false);
  };

  return (
    <ScrollView style={{ flex: 1, backgroundColor: '#050B08' }} contentContainerStyle={{ padding: 16 }}>
      <Text style={s.ref}>Order {orderRef}</Text>
      <Text style={s.hint}>The exact amount, including any service fee, is confirmed by AgriBridge when you pay. Order value {ugx(Number(amount) || 0)}.</Text>
      <Text style={s.h}>Pay with</Text>
      {(Object.keys(LABEL) as Method[]).filter((m) => m !== 'card' || prov.pesapal || prov.flutterwave).map((m) => (
        <Pressable key={m} style={[s.opt, method === m && s.optOn]} onPress={() => setMethod(m)}>
          <Text style={[s.optT, method === m && { color: '#032410' }]}>{LABEL[m]}</Text>
        </Pressable>
      ))}
      {method !== 'card' && (
        <>
          <Text style={s.h}>Mobile money number</Text>
          <TextInput style={s.input} placeholder="e.g. 0771234567" keyboardType="phone-pad" value={phone} onChangeText={setPhone} />
          <Text style={s.hint}>You will get a prompt on this phone to enter your PIN.</Text>
        </>
      )}
      <Button title="PAY NOW" busy={busy} onPress={pay} />
    </ScrollView>
  );
}

const s = StyleSheet.create({
  ref: { fontSize: 18, fontWeight: '800', marginBottom: 6 },
  h: { fontWeight: '700', fontSize: 16, marginTop: 14, marginBottom: 6 },
  input: { backgroundColor: '#0e1a13', borderRadius: 12, borderWidth: 1, borderColor: '#1c3a28', padding: 14, fontSize: 16 },
  opt: { borderWidth: 1.5, borderColor: GREEN, borderRadius: 12, padding: 14, marginBottom: 8 },
  optOn: { backgroundColor: GREEN },
  optT: { fontSize: 16, fontWeight: '600', color: GREEN },
  hint: { color: '#8FA79A', marginTop: 6, marginBottom: 12 },
});
