import React, { useEffect, useRef, useState } from 'react';
import { ActivityIndicator, StyleSheet, View } from 'react-native';
import { Text } from '../ui';
import { payStatus } from '../api';
import { Button } from '../ui';

export default function PayWaitScreen({ route, navigation }: any) {
  const { orderRef, message } = route.params;
  const [state, setState] = useState<'wait' | 'paid' | 'failed' | 'timeout'>('wait');
  const tries = useRef(0);

  useEffect(() => {
    let stop = false;
    const tick = async () => {
      if (stop) return;
      tries.current += 1;
      try {
        const r = await payStatus(orderRef);
        const st = r.status;
        if (st === 'paid') return setState('paid');
        if (st === 'failed' || st === 'cancelled') return setState('failed');
      } catch {}
      if (tries.current >= 40) return setState('timeout'); // ~2 min at 3s
      setTimeout(tick, 3000);
    };
    tick();
    return () => { stop = true; };
  }, [orderRef]);

  return (
    <View style={s.c}>
      {state === 'wait' && (<><ActivityIndicator size="large" color="#1B7F3B" /><Text style={s.t}>{message || 'Check your phone and enter your PIN to approve the payment.'}</Text><Text style={s.sub}>Order {orderRef}</Text></>)}
      {state === 'paid' && (<><Text style={s.big}>✅ Payment received</Text><Text style={s.sub}>Order {orderRef}</Text></>)}
      {state === 'failed' && (<><Text style={s.big}>Payment was declined or cancelled</Text><Text style={s.sub}>Your order is saved. Open Orders and tap Pay now to try again.</Text></>)}
      {state === 'timeout' && (<><Text style={s.big}>Still waiting…</Text><Text style={s.sub}>If you approved the payment it will show in Orders shortly.</Text></>)}
      {state !== 'wait' && <View style={{ marginTop: 24, alignSelf: 'stretch' }}><Button title="View my orders" onPress={() => navigation.navigate('Tabs', { screen: 'Orders' })} /></View>}
    </View>
  );
}

const s = StyleSheet.create({
  c: { flex: 1, alignItems: 'center', justifyContent: 'center', padding: 28, backgroundColor: '#050B08' },
  t: { fontSize: 17, textAlign: 'center', marginTop: 20 },
  big: { fontSize: 22, fontWeight: '800', textAlign: 'center' },
  sub: { color: '#8FA79A', marginTop: 10, textAlign: 'center' },
});
