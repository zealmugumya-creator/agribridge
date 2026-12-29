import React from 'react';
import { ActivityIndicator, Image, Pressable, ScrollView, StyleSheet, View } from 'react-native';
import { useFocusEffect } from '@react-navigation/native';
import { farmerOrders, myListings, myPayouts } from '../api';
import { useAuth } from '../auth';
import { firstName } from '../chrome';
import { BG, BORDER, GREEN, INK, MUTED } from '../config';
import { Card, Empty, Note, SecHead, Stat, Stats, count, net, ugx0 } from '../farmKit';
import { HEAD, Text } from '../ui';

const greet = () => { const h = new Date().getHours(); return h < 12 ? 'Good morning' : h < 17 ? 'Good afternoon' : 'Good evening'; };

export default function FarmerHomeScreen({ navigation }: any) {
  const { session } = useAuth();
  const [L, setL] = React.useState<any[] | null>(null);
  const [O, setO] = React.useState<any[]>([]);
  const [P, setP] = React.useState<any[]>([]);
  useFocusEffect(React.useCallback(() => {
    myListings().then(setL).catch(() => setL([]));
    farmerOrders().then(setO).catch(() => {});
    myPayouts().then(setP).catch(() => {});
  }, []));
  const avatar = (session?.user?.user_metadata as any)?.avatar_url;
  const live = (L || []).filter((l) => l.is_available !== false);
  const open = O.filter((o) => String(o.status || 'pending') === 'pending');
  const free = (l: any) => Math.max(0, Number(l.quantity_kg || 0) - Number(l.reserved_qty || 0));
  const first = (L || [])[0];
  return (
    <ScrollView style={{ flex: 1, backgroundColor: BG }} contentContainerStyle={{ padding: 16, paddingBottom: 140 }}>
      <View style={s.hello}>
        {avatar ? <Image source={{ uri: avatar }} style={s.av} /> : <View style={[s.av, { backgroundColor: '#12301f' }]} />}
        <View style={{ flex: 1, marginLeft: 14 }}>
          <Text style={{ color: MUTED, fontSize: 16 }}>{greet()}</Text>
          <Text style={{ fontFamily: HEAD, fontSize: 24, color: '#fff' }} numberOfLines={1}>{firstName(session)}</Text>
        </View>
        <Pressable style={s.ib} onPress={() => navigation.navigate('Alerts')}><Text style={{ fontSize: 22 }}>🔔</Text></Pressable>
        <Pressable style={s.ib} onPress={() => navigation.navigate('More')}><Text style={{ fontSize: 22 }}>☰</Text></Pressable>
      </View>

      <Pressable style={s.sell} onPress={() => navigation.navigate('AddListing')}>
        <View style={s.sellIc}><Text style={{ fontSize: 28 }}>🌾</Text></View>
        <View style={{ flex: 1 }}>
          <Text style={{ fontSize: 22, fontWeight: '800', color: '#fff' }}>Sell produce</Text>
          <Text style={{ color: MUTED, fontSize: 15, marginTop: 2 }}>List what you harvested and set your own price</Text>
        </View>
        <Text style={{ color: GREEN, fontSize: 26 }}>›</Text>
      </Pressable>

      <View style={{ height: 14 }} />
      <Stats>
        <Stat label="Active produce" value={String(live.length)} sub={`of ${(L || []).length} listing${(L || []).length === 1 ? '' : 's'}`} onPress={() => navigation.navigate('Sell')} />
        <Stat label="New orders" value={String(open.length)} sub={open.length ? 'waiting for you' : 'nothing to answer'} onPress={() => navigation.navigate('Received')} />
        <Stat label="Needs action" value={String(open.length)} sub={open.length ? 'open your orders' : 'all caught up'} onPress={() => navigation.navigate('Received')} />
        <Stat label="Awaiting payout" value={ugx0(net(P, 'pending'))} sub={count(P, 'paid') ? `${count(P, 'paid')} paid` : 'no payout paid yet'} onPress={() => navigation.navigate('FarmerEarnings')} />
      </Stats>

      <SecHead title="Needs your action" link="All orders" onLink={() => navigation.navigate('Received')} />
      {open.length === 0 ? (
        <Empty ic="✅" title="No orders waiting" body="You have answered every order you have. New ones appear here." cta="Sell produce" onCta={() => navigation.navigate('AddListing')} />
      ) : open.slice(0, 3).map((o) => (
        <Card key={o.id}><Text style={{ fontWeight: '800', fontSize: 16 }}>{o.product || o.crop_name || 'Order'} · {ugx0(Number(o.total_amount || o.total || 0))}</Text>
          <Text style={{ color: MUTED, marginTop: 4 }}>Tap All orders to confirm or cancel.</Text></Card>
      ))}

      <SecHead title="My produce" link="All produce" onLink={() => navigation.navigate('Sell')} />
      {L === null ? <ActivityIndicator color={GREEN} /> : first ? (
        <Card>
          <View style={{ flexDirection: 'row', gap: 14 }}>
            {first.image_url?.startsWith('http') ? <Image source={{ uri: first.image_url }} style={s.thumb} /> : <View style={[s.thumb, { alignItems: 'center', justifyContent: 'center', backgroundColor: '#12301f' }]}><Text style={{ fontSize: 30 }}>🌾</Text></View>}
            <View style={{ flex: 1 }}>
              <View style={{ flexDirection: 'row', justifyContent: 'space-between' }}>
                <Text style={{ fontSize: 20, fontWeight: '800', flex: 1 }} numberOfLines={1}>{first.crop_name}</Text>
                <Text style={{ color: GREEN, fontWeight: '800', fontSize: 18 }}>{ugx0(Number(first.price_per_kg))}</Text>
              </View>
              <Text style={{ color: MUTED, marginTop: 2 }}>{free(first)} kg free of {Number(first.quantity_kg || 0)} kg{first.district ? ' · ' + first.district : ''}</Text>
              <View style={[s.pill, first.is_available === false && { backgroundColor: '#2a2a2a' }]}><Text style={{ color: first.is_available === false ? MUTED : GREEN, fontWeight: '700' }}>{first.is_available === false ? 'Hidden' : 'Live'}</Text></View>
            </View>
          </View>
        </Card>
      ) : <Empty ic="🌱" title="No produce yet" body="List your first harvest so buyers can order it." cta="Sell produce" onCta={() => navigation.navigate('AddListing')} />}

      <SecHead title="Earnings" link="Details" onLink={() => navigation.navigate('FarmerEarnings')} />
      {P.length === 0 ? <Empty ic="💰" title="No payout record yet" body="A payout record is created after an order is delivered and the buyer payment is recorded." cta="See your orders" onCta={() => navigation.navigate('Received')} />
        : <Card><Text style={{ fontSize: 22, fontWeight: '800' }}>{ugx0(net(P, 'paid'))}</Text><Text style={{ color: MUTED }}>paid out · {ugx0(net(P, 'pending'))} awaiting</Text></Card>}
      <Note>Money shown here comes only from payout records the server creates after an order is delivered and paid. An order on its own is not money owed to you. Transport costs are not part of these figures — AgriBridge does not record a delivery charge on an order or a payout.</Note>

      <View style={s.ai}>
        <View style={{ flex: 1 }}>
          <Text style={{ fontSize: 22, fontWeight: '800', color: '#fff' }}>AI Farm Assistant</Text>
          <Text style={{ color: MUTED, fontSize: 15, marginTop: 4 }}>Ask about prices, pests or your harvest</Text>
          <Pressable style={s.askBtn} onPress={() => navigation.navigate('Doctor')}><Text style={{ color: INK, fontWeight: '800', fontSize: 17 }}>Ask AgriBridge AI ›</Text></Pressable>
        </View>
        <View style={s.orb}><View style={{ flexDirection: 'row', gap: 14 }}><View style={s.eye} /><View style={s.eye} /></View><View style={s.smile} /></View>
      </View>

      <Pressable style={s.promo} onPress={() => navigation.navigate('Contact')}>
        <Text style={{ fontSize: 44, marginRight: 14 }}>📢</Text>
        <View style={{ flex: 1 }}>
          <Text style={{ fontSize: 20, fontWeight: '800', color: '#fff' }}>Feature your produce on the homepage</Text>
          <Text style={{ color: '#b9e0c8', marginTop: 4 }}>Get seen by every visitor — from UGX 15,000/day</Text>
        </View>
        <Text style={{ color: '#fff', fontSize: 26 }}>›</Text>
      </Pressable>
    </ScrollView>
  );
}

const s = StyleSheet.create({
  hello: { flexDirection: 'row', alignItems: 'center', marginBottom: 20, marginTop: 6 },
  av: { width: 64, height: 64, borderRadius: 32 },
  ib: { width: 56, height: 56, borderRadius: 18, borderWidth: 1, borderColor: BORDER, alignItems: 'center', justifyContent: 'center', marginLeft: 10, backgroundColor: '#0c150f' },
  sell: { flexDirection: 'row', alignItems: 'center', gap: 14, borderWidth: 1.5, borderColor: '#1f6b3f', borderRadius: 24, padding: 18, backgroundColor: '#0e2a19' },
  sellIc: { width: 60, height: 60, borderRadius: 18, backgroundColor: '#17e06b', alignItems: 'center', justifyContent: 'center' },
  thumb: { width: 76, height: 76, borderRadius: 14 },
  pill: { alignSelf: 'flex-start', backgroundColor: '#0f3a22', borderRadius: 14, paddingHorizontal: 14, paddingVertical: 5, marginTop: 8 },
  ai: { flexDirection: 'row', alignItems: 'center', borderWidth: 1, borderColor: '#1f6b3f', borderRadius: 26, padding: 22, marginTop: 24, backgroundColor: '#0e2a19' },
  askBtn: { alignSelf: 'flex-start', backgroundColor: '#25e87b', borderRadius: 16, paddingHorizontal: 22, paddingVertical: 14, marginTop: 16 },
  orb: { width: 104, height: 104, borderRadius: 52, borderWidth: 3, borderColor: '#17e06b', alignItems: 'center', justifyContent: 'center', backgroundColor: '#0a1f14' },
  eye: { width: 14, height: 14, borderRadius: 7, backgroundColor: '#17e06b' },
  smile: { width: 38, height: 18, borderBottomLeftRadius: 19, borderBottomRightRadius: 19, borderWidth: 3, borderTopWidth: 0, borderColor: '#17e06b', marginTop: 6 },
  promo: { flexDirection: 'row', alignItems: 'center', borderRadius: 26, padding: 20, marginTop: 18, backgroundColor: '#1a5733' },
});
