import React, { useEffect, useState } from 'react';
import { Alert, Pressable, ScrollView, StyleSheet, Text, TextInput } from 'react-native';
import { createOrder, getProviders, startMomo } from '../api';
import { useAuth } from '../auth';
import { useCart } from '../cart';
import { Button, ugx } from '../ui';
import { GREEN } from '../config';

type Method = 'momo' | 'airtel' | 'cash';
const LABEL: Record<Method, string> = { momo: 'MTN Mobile Money', airtel: 'Airtel Money', cash: 'Cash on delivery' };

export default function CheckoutScreen({ navigation }: any) {
  const { lines, total, clear } = useCart();
  const { session } = useAuth();
  const [method, setMethod] = useState<Method>('momo');
  const [address, setAddress] = useState('');
  const [phone, setPhone] = useState(''); // never pre-filled: the buyer types their own number
  const [prov, setProv] = useState<Record<string, boolean>>({});
  const [busy, setBusy] = useState(false);

  useEffect(() => { getProviders().then((r) => setProv(r.providers || {})).catch(() => {}); }, []);

  const pay = async () => {
    if (address.trim().length < 5) return Alert.alert('Delivery address', 'Please enter where we should deliver.');
    if (method !== 'cash' && phone.replace(/\D/g, '').length < 9) return Alert.alert('Phone number', 'Enter the mobile money number to charge.');
    setBusy(true);
    try {
      const o = await createOrder(lines, address.trim(), method === 'cash' ? 'cash' : method);
      if (method === 'cash') {
        clear();
        Alert.alert('Order placed', 'Reference ' + o.order_ref + '. Pay the rider on delivery.');
        return navigation.popToTop();
      }
      const provider = method === 'momo' ? (prov.mtn_momo_direct ? 'mtn_momo_direct' : 'flw_momo_mtn') : prov.airtel_momo_direct ? 'airtel_momo_direct' : 'flw_momo_airtel';
      const r = await startMomo(provider, o.order_ref, total, phone.trim(), session?.user.email || '');
      if (!r.ok) {
        clear();
        Alert.alert('Order saved, payment not started', (r.error || 'Could not start payment') + '. Find your order under Orders to pay again or choose cash.');
        return navigation.popToTop();
      }
      clear();
      navigation.replace('PayWait', { orderRef: o.order_ref, message: r.message });
    } catch (e: any) {
      Alert.alert('Could not place order', e.message);
    }
    setBusy(false);
  };

  return (
    <ScrollView style={{ flex: 1, backgroundColor: '#F4FAF5' }} contentContainerStyle={{ padding: 16 }}>
      <Text style={s.h}>Delivery address</Text>
      <TextInput style={s.input} placeholder="Village, street, landmark, district" value={address} onChangeText={setAddress} multiline />
      <Text style={s.h}>Payment</Text>
      {(Object.keys(LABEL) as Method[]).map((m) => (
        <Pressable key={m} style={[s.opt, method === m && s.optOn]} onPress={() => setMethod(m)}>
          <Text style={[s.optT, method === m && { color: '#fff' }]}>{LABEL[m]}</Text>
        </Pressable>
      ))}
      {method !== 'cash' && (
        <>
          <Text style={s.h}>Mobile money number</Text>
          <TextInput style={s.input} placeholder="e.g. 0771234567" keyboardType="phone-pad" value={phone} onChangeText={setPhone} />
          <Text style={s.hint}>You will get a prompt on this phone to enter your PIN.</Text>
        </>
      )}
      <Text style={s.total}>Total {ugx(total)}</Text>
      <Button title={method === 'cash' ? 'Place order' : 'PAY NOW'} busy={busy} onPress={pay} />
    </ScrollView>
  );
}

const s = StyleSheet.create({
  h: { fontWeight: '700', fontSize: 16, marginTop: 14, marginBottom: 6 },
  input: { backgroundColor: '#fff', borderRadius: 12, borderWidth: 1, borderColor: '#cfe3d4', padding: 14, fontSize: 16 },
  opt: { borderWidth: 1.5, borderColor: GREEN, borderRadius: 12, padding: 14, marginBottom: 8 },
  optOn: { backgroundColor: GREEN },
  optT: { fontSize: 16, fontWeight: '600', color: GREEN },
  hint: { color: '#667', marginTop: 6 },
  total: { fontSize: 20, fontWeight: '800', textAlign: 'center', marginVertical: 18 },
});
