import React from 'react';
import { Pressable, ScrollView, StyleSheet, View } from 'react-native';
import { BORDER, CARD, GREEN, INK, MUTED } from '../config';
import { Text } from '../ui';
import { ussdCall } from '../api_info';
import { Bullets, Card, Page } from '../infoKit';

const START = 'Enter *789# to start\nAgriBridge service';
const sid = 'native-' + Math.random().toString(36).slice(2, 10);

function fallback(text: string): string {
  const inputs = text ? text.split('*') : [];
  const d = inputs.length;
  const menu = 'CON Welcome to AgriBridge 🌾\nUganda Farm-to-Table\n\n1. Crop Prices\n2. List Produce\n3. Find Buyers\n4. Animal Prices\n5. Training Tips\n6. My Account\n7. Register';
  if (text === '') return menu;
  if (inputs[0] === '1') return d === 1 ? 'CON Choose crop:\n1. Maize\n2. Matooke\n3. Tomatoes\n4. Coffee\n5. Cassava\n0. Back' : 'END Maize price Kampala:\nUGX 750/kg (↑5%)\nNational avg: UGX 720/kg';
  if (inputs[0] === '4') return d === 1 ? 'CON Animal Prices:\n1. Cattle\n2. Goats\n3. Chicken\n4. Fish\n0. Back' : 'END Cattle (Ankole):\nUGX 2,500,000–3,500,000/head\nContact: *789# opt 3 for buyers';
  if (inputs[0] === '2') return d === 1 ? 'CON Select crop:\n1. Maize\n2. Matooke\n3. Tomatoes\n4. Other' : 'END Listing created!\nRef: AB-' + Math.floor(Math.random() * 90000 + 10000) + '\nBuyers will contact you.';
  if (inputs[0] === '7') return d === 1 ? 'CON Enter your name\n(type and press Send)' : d === 2 ? 'CON Select district:\n1. Kampala  2. Mbarara\n3. Gulu  4. Jinja' : 'END Registration done!\nWelcome to AgriBridge!\nSMS sent to your phone.';
  return menu;
}

export default function UssdScreen({ navigation, route }: any) {
  const [screen, setScreen] = React.useState(START);
  const [dial, setDial] = React.useState('');
  const [inSession, setIn] = React.useState(false);
  const [acc, setAcc] = React.useState('');
  const [input, setInput] = React.useState('');
  const timer = React.useRef<any>(null);
  React.useEffect(() => () => clearTimeout(timer.current), []);

  const reset = () => { clearTimeout(timer.current); setDial(''); setIn(false); setAcc(''); setInput(''); setScreen(START); };
  async function call(text: string) {
    const raw = (await ussdCall(sid, text)) ?? fallback(text);
    const end = raw.startsWith('END');
    const msg = raw.replace(/^(CON|END)\s*/, '');
    setScreen(msg + (end ? '\n─────────────\n[Session ended]' : ''));
    if (end) {
      setIn(false);
      timer.current = setTimeout(() => { setScreen('Session ended.\nDial *789# again to start.'); setDial(''); setAcc(''); setInput(''); }, 3500);
    }
  }
  const press = (k: string) => {
    if (inSession) { const n = input + k; setInput(n); setScreen((p) => p + k); return; }
    const n = dial + k; setDial(n); setScreen(n);
  };
  async function send() {
    if (!inSession) {
      if (dial.includes('789')) { setScreen('Connecting to AgriBridge…'); setIn(true); setAcc(''); setInput(''); await call(''); }
      return;
    }
    const v = input.trim(); if (!v) return;
    const next = acc ? acc + '*' + v : v;
    setAcc(next); setInput(''); setScreen('Sending…'); await call(next);
  }
  const keys = ['1', '2', '3', '4', '5', '6', '7', '8', '9', '*', '0', '#'];
  return (
    <Page title="📱 USSD Simulator" sub="Works on any phone — even without internet">
      <View style={{ alignItems: 'center', marginBottom: 16 }}>
        <Text style={{ fontSize: 18, fontWeight: '700', textAlign: 'center' }}>Dial <Text style={{ color: GREEN }}>*789#</Text> on any MTN or Airtel phone</Text>
        <Text style={{ color: MUTED, fontSize: 13.5, lineHeight: 21, marginTop: 8, textAlign: 'center' }}>No smartphone needed. Check crop prices, list produce, find buyers, get animal prices, and get farming tips — all via USSD. Now includes Animal Marketplace!</Text>
      </View>
      <View style={s.phone}>
        <ScrollView style={s.screen} contentContainerStyle={{ padding: 12 }}><Text style={{ color: '#9dffb9', fontFamily: 'monospace', fontSize: 14, lineHeight: 20 }}>{screen}</Text></ScrollView>
        <Text style={{ textAlign: 'center', color: MUTED, fontSize: 12, marginVertical: 8 }}>AgriBridge *789#</Text>
        <View style={s.pad}>
          {keys.map((k) => (
            <Pressable key={k} style={s.key} onPress={() => press(k)}><Text style={{ fontSize: 20, fontWeight: '700' }}>{k}</Text></Pressable>
          ))}
          <Pressable style={[s.key, s.wide, { backgroundColor: GREEN }]} onPress={send}><Text style={{ color: INK, fontWeight: '800' }}>📞 Send / Dial</Text></Pressable>
          <Pressable style={[s.key, s.wide, { borderColor: '#f44336' }]} onPress={reset}><Text style={{ fontWeight: '700' }}>🔄 Reset</Text></Pressable>
        </View>
      </View>
      <Text style={{ fontSize: 12.5, color: MUTED, textAlign: 'center', marginVertical: 12 }}>Press * 7 8 9 # then tap Send</Text>
      <Card>
        <Text style={{ fontWeight: '700', fontSize: 15, marginBottom: 12 }}>📋 USSD Menu Guide</Text>
        <Bullets items={['1️⃣ Check crop prices by district', '2️⃣ List your produce for sale', '3️⃣ Find buyers (vendors/hotels/exporters)', '4️⃣ Animal prices (cattle, goats, poultry)', '5️⃣ Training tips & weather', '6️⃣ My account & support', '7️⃣ Register as a new farmer']} />
      </Card>
    </Page>
  );
}
const s = StyleSheet.create({
  phone: { backgroundColor: CARD, borderWidth: 1, borderColor: BORDER, borderRadius: 24, padding: 14 },
  screen: { height: 190, backgroundColor: '#03140b', borderRadius: 12, borderWidth: 1, borderColor: BORDER },
  pad: { flexDirection: 'row', flexWrap: 'wrap', gap: 8, justifyContent: 'space-between' },
  key: { width: '31%', paddingVertical: 13, borderRadius: 12, borderWidth: 1, borderColor: BORDER, alignItems: 'center', backgroundColor: '#0a1610' },
  wide: { width: '48.5%' },
});
