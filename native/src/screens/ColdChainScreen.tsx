import React from 'react';
import { View } from 'react-native';
import { GREEN, MUTED, BG, BORDER } from '../config';
import { Text } from '../ui';
import { AMBER, Btn, Card, Page, Row, SectionTitle, ServiceForm, Tag, sc } from '../infoKit';

const FACS = [
  { name: 'Namanve Cold Rooms', loc: 'Namanve, Kampala', temp: '-2 to 8C', cap: '200 pallets', price: 'UGX 15,000/pallet/day', ok: true },
  { name: 'Fresh Handling Ltd', loc: 'Luzira, Kampala', temp: '0 to 12C', cap: '350 pallets', price: 'UGX 12,000/pallet/day', ok: true },
  { name: 'AgriStore Jinja', loc: 'Jinja Road', temp: '4 to 10C', cap: '80 pallets', price: 'UGX 9,000/pallet/day', ok: true },
  { name: 'Mbarara Cold Hub', loc: 'Mbarara Town', temp: '-1 to 6C', cap: '120 pallets', price: 'UGX 11,000/pallet/day', ok: false },
];
const TRUCKS = [
  { name: 'AgriBridge Reefer', cov: 'Kampala + Wakiso', rate: 'UGX 800/km', cap: '5 tonnes' },
  { name: 'Sendy Cold Transport', cov: 'Kenya, Uganda, Tanzania', rate: 'UGX 650/km', cap: '3 tonnes' },
  { name: 'FarmFreight Uganda', cov: 'All Uganda districts', rate: 'UGX 550/km', cap: '8 tonnes' },
];

export default function ColdChainScreen({ navigation, route }: any) {
  const [form, setForm] = React.useState<{ key: string; provider: string } | null>(null);
  const [sms, setSms] = React.useState(false);
  return (
    <Page title="❄️ Cold Chain and Storage" sub="Find cold storage, book refrigerated transport, prevent post-harvest losses">
      <Card>
        <View style={{ flexDirection: 'row', gap: 14, alignItems: 'center' }}>
          <Text style={{ fontSize: 38 }}>🌤️</Text>
          <View style={{ flex: 1 }}>
            <Text style={{ fontSize: 19, fontWeight: '800' }}>26°C · Kampala</Text>
            <Text style={{ color: MUTED, fontSize: 12.5 }}>Partly cloudy · Good conditions for transport today</Text>
          </View>
        </View>
        <View style={{ marginTop: 12 }}>
          <Btn title="📲 Get SMS Alerts" onPress={() => setSms(true)} />
          {sms && <Text style={{ color: GREEN, fontSize: 12.5, marginTop: 8 }}>📲 Weather SMS alerts activated! You will receive forecasts every Monday morning.</Text>}
        </View>
      </Card>
      <Card border={AMBER} style={{ backgroundColor: '#2a1400' }}>
        <View style={{ flexDirection: 'row', gap: 12 }}>
          <Text style={{ fontSize: 24 }}>⚠️</Text>
          <View style={{ flex: 1 }}>
            <Text style={{ fontWeight: '700', color: AMBER, marginBottom: 4 }}>Spoilage Risk Alert</Text>
            <Text style={{ color: MUTED, fontSize: 13 }}>Book cold storage to prevent losses. Pick a facility below and tap Book Storage</Text>
          </View>
        </View>
      </Card>
      {form && <ServiceForm formKey={form.key} provider={form.provider} onClose={() => setForm(null)} />}
      <SectionTitle a="🧊 Cold" b="Storage Facilities" />
      {FACS.map((f) => (
        <Card key={f.name}>
          <View style={{ flexDirection: 'row', gap: 10, alignItems: 'center', marginBottom: 10 }}>
            <Text style={{ fontSize: 26 }}>❄️</Text>
            <View style={{ flex: 1 }}>
              <Text style={{ fontWeight: '700' }}>{f.name}</Text>
              <Text style={{ color: MUTED, fontSize: 12.5 }}>📍 {f.loc}</Text>
            </View>
            <Tag text={f.ok ? 'Available' : 'Full'} color={f.ok ? '#00c853' : '#f44336'} />
          </View>
          <Row a="Temperature" b={f.temp} bColor="#29b6f6" />
          <Row a="Capacity" b={f.cap} />
          <Row a="Price" b={f.price} bColor={GREEN} />
          <View style={{ marginTop: 10 }}>
            <Btn title={f.ok ? '📅 Book Storage' : 'Currently Full'} disabled={!f.ok} color="#29b6f6" onPress={() => setForm({ key: 'cold_storage', provider: f.name })} />
          </View>
        </Card>
      ))}
      <View style={{ height: 12 }} />
      <SectionTitle a="🚛 Refrigerated" b="Transport" />
      {TRUCKS.map((t) => (
        <Card key={t.name}>
          <Tag text="🚛 Refrigerated" />
          <Text style={sc.title}>{t.name}</Text>
          <Text style={sc.desc}>📍 {t.cov}{'\n'}💰 {t.rate} · 📦 {t.cap}</Text>
          <Btn title="Book Vehicle" onPress={() => setForm({ key: 'refrigerated_transport', provider: t.name })} />
        </Card>
      ))}
    </Page>
  );
}
