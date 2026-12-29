import React from 'react';
import { ActivityIndicator, Alert, Image, Pressable, ScrollView, StyleSheet, View } from 'react-native';
import { useFocusEffect } from '@react-navigation/native';
import { Listing, farmerOrders, myListings, removeListing } from '../api';
import { BG, BORDER, GREEN, MUTED } from '../config';
import { Card, Chips, Empty, Note, Stat, Stats, Title, ugx0 } from '../farmKit';
import { Text } from '../ui';

type L = Listing & { is_available?: boolean; reserved_qty?: number };
const free = (l: L) => Math.max(0, Number(l.quantity_kg || 0) - Number(l.reserved_qty || 0));
const state = (l: L) => (l.is_available === false ? 'hidden' : free(l) <= 0 ? 'sold' : free(l) <= Number(l.quantity_kg || 0) * 0.1 ? 'low' : 'live');
const LABEL: Record<string, string> = { live: 'Live', low: 'Low stock', sold: 'Fully reserved', hidden: 'Hidden' };

export default function SellScreen({ navigation }: any) {
  const [rows, setRows] = React.useState<L[] | null>(null);
  const [open, setOpen] = React.useState(0);
  const [f, setF] = React.useState('all');
  const [err, setErr] = React.useState('');
  const load = React.useCallback(async () => {
    try { setErr(''); setRows((await myListings()) as L[]); } catch (e: any) { setErr(e.message); setRows((r) => r ?? []); }
    farmerOrders().then((o) => setOpen(o.filter((x) => (x.status || 'pending') === 'pending').length)).catch(() => {});
  }, []);
  useFocusEffect(React.useCallback(() => { load(); }, [load]));
  if (!rows) return <View style={{ flex: 1, backgroundColor: BG, justifyContent: 'center' }}><ActivityIndicator color={GREEN} size="large" /></View>;
  const n = (k: string) => rows.filter((l) => state(l) === k).length;
  const shown = f === 'all' ? rows : rows.filter((l) => state(l) === f);
  const live = rows.filter((l) => l.is_available !== false);
  return (
    <ScrollView style={{ flex: 1, backgroundColor: BG }} contentContainerStyle={{ padding: 16, paddingBottom: 140 }}>
      <Title>My produce</Title>
      {err ? <Text style={{ color: '#ff6b6b', marginBottom: 10 }}>{err}</Text> : null}
      <Stats>
        <Stat label="Listings" value={String(rows.length)} sub="created by you" />
        <Stat label="Active now" value={String(live.length)} sub="buyers can order" />
        <Stat label="Quantity free" value={`${live.reduce((a, l) => a + free(l), 0)} kg`} sub="not reserved by orders" />
        <Stat label="Needs action" value={String(open)} sub="open your orders" onPress={() => navigation.navigate('Received')} />
      </Stats>
      <View style={{ height: 14 }} />
      <Chips value={f} onChange={setF} items={[{ k: 'all', label: `All (${rows.length})` }, { k: 'live', label: `Live (${n('live')})` }, { k: 'low', label: `Low stock (${n('low')})` }, { k: 'sold', label: `Fully reserved (${n('sold')})` }, { k: 'hidden', label: `Hidden (${n('hidden')})` }]} />
      {shown.length === 0 ? <Empty ic="🌱" title="No produce here" body="List your harvest so buyers can order it." cta="Sell produce" onCta={() => navigation.navigate('AddListing')} /> : shown.map((l) => (
        <Card key={l.id}>
          <View style={{ flexDirection: 'row', gap: 14 }}>
            {l.image_url?.startsWith('http') ? <Image source={{ uri: l.image_url }} style={s.thumb} /> : <View style={[s.thumb, { backgroundColor: '#12301f', alignItems: 'center', justifyContent: 'center' }]}><Text style={{ fontSize: 30 }}>🌾</Text></View>}
            <View style={{ flex: 1 }}>
              <View style={{ flexDirection: 'row', justifyContent: 'space-between' }}>
                <Text style={{ fontSize: 20, fontWeight: '800', flex: 1 }} numberOfLines={1}>{l.crop_name}</Text>
                <View style={{ alignItems: 'flex-end' }}><Text style={{ color: GREEN, fontWeight: '800', fontSize: 18 }}>{ugx0(Number(l.price_per_kg))}</Text><Text style={{ color: MUTED }}>per {l.unit || 'kg'}</Text></View>
              </View>
              <Text style={{ color: MUTED, marginTop: 2 }}>{free(l)} kg free of {Number(l.quantity_kg || 0)} kg{l.district ? ' · ' + l.district : ''}</Text>
              <View style={s.pill}><Text style={{ color: state(l) === 'hidden' ? MUTED : GREEN, fontWeight: '700' }}>{LABEL[state(l)]}</Text></View>
              <Text style={{ color: MUTED, marginTop: 8, fontSize: 15 }}>{l.is_available === false ? 'Hidden from buyers.' : 'Buyers can order this now.'}</Text>
              <Pressable style={s.edit} onPress={() => navigation.navigate('EditListing', { listing: l })}><Text style={{ color: GREEN, fontWeight: '700', fontSize: 16 }}>Edit listing</Text></Pressable>
              {l.is_available !== false && (
                <Pressable style={s.hide} onPress={() => Alert.alert('Hide from buyers?', 'It stays in your list and orders already placed are not affected.', [{ text: 'Cancel' }, { text: 'Hide', onPress: async () => { try { await removeListing(l.id); load(); } catch (e: any) { Alert.alert('Failed', e.message); } } }])}>
                  <Text style={{ color: '#cfe3d6', fontSize: 16 }}>Hide from buyers</Text>
                </Pressable>
              )}
            </View>
          </View>
        </Card>
      ))}
      <Note>Quantity free is your listed quantity minus what buyers have already reserved — it updates as orders come in. Edit listing changes the name, quantity and price, and Hide from buyers takes a listing off the marketplace without deleting it. Anything already reserved by an order stays as it is.</Note>
      <Text style={{ color: GREEN, fontWeight: '800', fontSize: 20, marginTop: 22 }} onPress={() => navigation.navigate('AddListing')}>+ Sell produce</Text>
    </ScrollView>
  );
}
const s = StyleSheet.create({
  thumb: { width: 76, height: 76, borderRadius: 14 },
  pill: { alignSelf: 'flex-start', backgroundColor: '#0f3a22', borderRadius: 14, paddingHorizontal: 14, paddingVertical: 5, marginTop: 8 },
  edit: { alignSelf: 'flex-start', borderWidth: 1.5, borderColor: GREEN, borderRadius: 14, paddingHorizontal: 20, paddingVertical: 14, marginTop: 12 },
  hide: { alignSelf: 'flex-start', borderWidth: 1, borderColor: BORDER, borderRadius: 14, paddingHorizontal: 20, paddingVertical: 14, marginTop: 10 },
});
