import React from 'react';
import { View } from 'react-native';
import { Text } from '../ui';
import { Btn, Card, Notice, Page, sc } from '../infoKit';

// On the website these four buttons only show a confirmation message (no backend call).
const ITEMS = [
  { ic: '📜', t: 'Digital Phytosanitary Certificate (ePhyto)', d: 'MAAIF-issued digital certificate. QR code for customs. Required for EU, UK, US exports. 2–5 days processing.', b: 'Apply Now', msg: () => '📜 ePhyto application started. MAAIF inspector visits within 3 days.' },
  { ic: '📄', t: 'AfCFTA Rules of Origin Checker', d: 'Check if your product qualifies for zero-duty exports to 54 African countries under AfCFTA.', b: 'Check Eligibility', msg: () => '✅ Enter your crop and destination country to check AfCFTA duty rate.' },
  { ic: '🔗', t: 'Blockchain Farm-to-Buyer Traceability', d: 'QR code per batch. Farm GPS, inputs, harvest date, health certs. EUDR compliant for coffee, cocoa, palm oil.', b: 'Start Traceability', msg: () => '🔗 Blockchain trace started! Ref: BATCH-' + Date.now().toString(36).toUpperCase().slice(-6) },
  { ic: '👔', t: 'Export Buyer Matchmaking', d: 'Connect with verified EU, US, UK and UAE buyers for coffee, vanilla, sesame and fresh produce.', b: 'Find Buyers', msg: () => 'Opening export buyer directory — 47 active buyers' },
];

export default function ExportScreen({ navigation, route }: any) {
  const [msg, setMsg] = React.useState('');
  return (
    <Page title="🌍 Export and AfCFTA Tools" sub="Export certification, blockchain traceability, EU/US standards — unlock premium prices">
      <Card border="#7c4dff66" style={{ backgroundColor: '#1d0a55' }}>
        <View style={{ flexDirection: 'row', gap: 14, alignItems: 'center' }}>
          <Text style={{ fontSize: 38 }}>💎</Text>
          <View style={{ flex: 1 }}>
            <Text style={{ fontWeight: '700', color: '#fff', marginBottom: 4 }}>Export prices are 3–5× higher than local prices</Text>
            <Text style={{ fontSize: 13, color: 'rgba(255,255,255,0.7)' }}>Vanilla: UGX 80,000/kg local vs UGX 250,000/kg export · Coffee: UGX 12,000 vs UGX 35,000 to EU</Text>
          </View>
        </View>
      </Card>
      <Notice kind="ok" text={msg} />
      {ITEMS.map((i) => (
        <Card key={i.t}>
          <Text style={{ fontSize: 30, marginBottom: 8 }}>{i.ic}</Text>
          <Text style={sc.title}>{i.t}</Text>
          <Text style={sc.desc}>{i.d}</Text>
          <Btn title={i.b} onPress={() => setMsg(i.msg())} />
        </Card>
      ))}
    </Page>
  );
}
