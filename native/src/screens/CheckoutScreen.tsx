import React, { useEffect, useRef, useState } from 'react';
import * as WebBrowser from 'expo-web-browser';
import { Alert, Pressable, ScrollView, StyleSheet } from 'react-native';
import { Text, TextInput } from '../ui';
import { createOrder, feeQuote, getProviders, startMomo, warmUp } from '../api';
import { useAuth } from '../auth';
import { useCart } from '../cart';
import { Button, ugx } from '../ui';
import { useI18n } from '../i18n';
import { GREEN } from '../config';

type Method = 'momo' | 'airtel' | 'card' | 'bank' | 'cash';
const LABEL: Record<Method, string> = { momo: 'MTN Mobile Money', airtel: 'Airtel Money', card: 'Card (secure page)', bank: 'Bank transfer', cash: 'Cash on delivery' };

export default function CheckoutScreen({ navigation }: any) {
  const { lines, total, clear } = useCart();
  const { t } = useI18n();
  const { session } = useAuth();
  const [method, setMethod] = useState<Method>('cash');
  // Same request body => same key, so a retry after a timeout can never create a second order.
  const idem = useRef<{ sig: string; key: string }>({ sig: '', key: '' });
  const [address, setAddress] = useState('');
  const [phone, setPhone] = useState(''); // never pre-filled: the buyer types their own number
  const [prov, setProv] = useState<Record<string, boolean>>({});
  const [banks, setBanks] = useState<any[]>([]);
  const [fee, setFee] = useState(0);
  const [busy, setBusy] = useState(false);

  useEffect(() => { warmUp(); }, []);

  useEffect(() => { getProviders().then((r) => { setProv(r.providers || {}); setBanks(Array.isArray(r.bank_accounts) ? r.bank_accounts : []); }).catch(() => {}); }, []);

  useEffect(() => {
    setFee(0);
    if (method !== 'momo' && method !== 'airtel' && method !== 'card') return;
    let live = true;
    feeQuote(lines.map((l) => ({ farmer_id: l.farmerId ?? null, amount: l.price * l.qty })), method)
      .then((q) => { if (live && q.enabled && q.buyer_fee) setFee(q.buyer_fee); })
      .catch(() => {});
    return () => { live = false; };
  }, [method, lines]);

  // Only offer what the server says is live; cash and bank transfer always work.
  const avail = (m: Method) =>
    m === 'momo' ? !!(prov.momo || prov.mtn_momo_direct || prov.flutterwave)
    : m === 'airtel' ? !!(prov.airtel || prov.airtel_momo_direct || prov.flutterwave)
    : m === 'card' ? !!(prov.pesapal || prov.flutterwave || prov.card)
    : true;

  const pay = async () => {
    if (address.trim().length < 5) return Alert.alert('Delivery address', 'Please enter where we should deliver.');
    if ((method === 'momo' || method === 'airtel') && phone.replace(/\D/g, '').length < 9) return Alert.alert('Phone number', 'Enter the mobile money number to charge.');
    setBusy(true);
    try {
      const sig = JSON.stringify([lines.map((l) => [l.id, l.qty, l.price]), address.trim(), method]);
      if (idem.current.sig !== sig) idem.current = { sig, key: Math.random().toString(36).slice(2) + Date.now().toString(36) };
      const o = await createOrder(lines, address.trim(), method, idem.current.key);
      if (method === 'bank') {
        clear();
        const b = banks[0];
        Alert.alert('Order placed', b ? `Send ${ugx(total)} to ${b.bank}, account ${b.account_number} (${b.account_name}). Use ${o.order_ref} as the reference. We confirm once the money arrives.` : 'Order ' + o.order_ref + ' saved. We will contact you with bank details.');
        return navigation.popToTop();
      }
      if (method === 'card') {
        const provider = prov.pesapal ? 'pesapal' : 'flutterwave';
        const r = await startMomo(provider, o.order_ref, total + fee, phone.trim(), session?.user.email || '');
        clear();
        if (r.ok && r.link) {
          await WebBrowser.openBrowserAsync(r.link);
          return navigation.replace('PayWait', { orderRef: o.order_ref, message: 'Complete the card payment, then wait here for confirmation.' });
        }
        Alert.alert('Order saved, payment not started', (r.error || 'Card payment is unavailable') + '. Find your order under Orders.');
        return navigation.popToTop();
      }
      if (method === 'cash') {
        clear();
        Alert.alert('Order placed', 'Reference ' + o.order_ref + '. Pay the rider on delivery.');
        return navigation.popToTop();
      }
      const provider = method === 'momo' ? (prov.mtn_momo_direct ? 'mtn_momo_direct' : 'flw_momo_mtn') : prov.airtel_momo_direct ? 'airtel_momo_direct' : 'flw_momo_airtel';
      const r = await startMomo(provider, o.order_ref, total + fee, phone.trim(), session?.user.email || '');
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
    <ScrollView style={{ flex: 1, backgroundColor: '#050B08' }} contentContainerStyle={{ padding: 16 }}>
      <Text style={s.h}>{t('deliveryAddress')}</Text>
      <TextInput style={s.input} placeholder="Village, street, landmark, district" value={address} onChangeText={setAddress} multiline />
      <Text style={s.h}>{t('payment')}</Text>
      {(Object.keys(LABEL) as Method[]).filter(avail).map((m) => (
        <Pressable key={m} style={[s.opt, method === m && s.optOn]} onPress={() => setMethod(m)}>
          <Text style={[s.optT, method === m && { color: '#032410' }]}>{LABEL[m]}</Text>
        </Pressable>
      ))}
      {(method === 'momo' || method === 'airtel') && (
        <>
          <Text style={s.h}>{t('phoneMoney')}</Text>
          <TextInput style={s.input} placeholder="e.g. 0771234567" keyboardType="phone-pad" value={phone} onChangeText={setPhone} />
          <Text style={s.hint}>{t('pinHint')}</Text>
        </>
      )}
      {fee > 0 && <Text style={s.hint}>Includes {ugx(fee)} service fee</Text>}
      <Text style={s.total}>{t('total')} {ugx(total + fee)}</Text>
      <Button title={method === 'cash' || method === 'bank' ? t('placeOrder') : t('payNow')} busy={busy} onPress={pay} />
    </ScrollView>
  );
}

const s = StyleSheet.create({
  h: { fontWeight: '700', fontSize: 16, marginTop: 14, marginBottom: 6 },
  input: { backgroundColor: '#0e1a13', borderRadius: 12, borderWidth: 1, borderColor: '#1c3a28', padding: 14, fontSize: 16 },
  opt: { borderWidth: 1.5, borderColor: GREEN, borderRadius: 12, padding: 14, marginBottom: 8 },
  optOn: { backgroundColor: GREEN },
  optT: { fontSize: 16, fontWeight: '600', color: GREEN },
  hint: { color: '#8FA79A', marginTop: 6 },
  total: { fontSize: 20, fontWeight: '800', textAlign: 'center', marginVertical: 18 },
});
