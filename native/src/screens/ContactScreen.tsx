import React from 'react';
import { Pressable, View } from 'react-native';
import { GREEN, INK, MUTED, BORDER, CARD } from '../config';
import { Text } from '../ui';
import { sendContact, sessionInfo } from '../api_info';
import { Btn, Card, Field, Notice, Page, SectionTitle, Select, open } from '../infoKit';

const FAQ: [string, string][] = [
  ['How do I register as a farmer?', 'Click "Join Free" in the top right, fill in your name, phone and district — under 2 minutes. Or dial *789# from any MTN or Airtel phone.'],
  ['Can I sell both crops and animals?', 'Yes! AgriBridge supports both. List your crops on the Marketplace and your livestock, poultry, fish, or honey on the Animals page. Both are free to list.'],
  ['Is AgriBridge free for farmers?', 'Yes — listing your produce or animals is always free. We charge a small 2.5% commission only when a transaction is completed successfully.'],
  ['How does the *789# USSD work?', 'Dial *789# from any MTN or Airtel phone. No internet needed. You can check crop prices, animal prices, list produce, find buyers, and get farming tips — in English or Luganda.'],
  ['How does payment work?', 'Buyers pay via MTN Mobile Money or Airtel Money. Funds are held securely until delivery is confirmed, then released to the farmer. No bank account needed.'],
  ['How does the AI Animal Doctor work?', 'Go to the Animals page → scroll down to AI Animal Doctor. Select your animal type and symptom, and the AI gives instant diagnosis with treatment and prevention advice. It covers ECF, FMD, Newcastle, Mastitis, ASF, and more. Book a real vet visit directly from the same page.'],
  ['Do animals need health certificates?', 'Health certificates are optional but recommended. Certified animals command higher prices. AgriBridge helps connect you with licensed vets who can issue MAAIF-approved certificates. Animals marked 🏥 have health certs available.'],
  ['How do I contact AgriBridge for support?', '📞 Call/WhatsApp: +256 755 966 690\n📧 Email: agribrige@gmail.com\n📱 USSD: Dial *789# → Option 6 → Support'],
];
const ROLES = ['Farmer', 'Buyer / Vendor', 'Hotel / Restaurant', 'Investor', 'NGO / Government', 'Livestock Farmer', 'Other'];

export default function ContactScreen({ navigation, route }: any) {
  const [openIdx, setOpenIdx] = React.useState(-1);
  const [name, setName] = React.useState('');
  const [contact, setContact] = React.useState('');
  const [role, setRole] = React.useState('Farmer');
  const [message, setMessage] = React.useState('');
  const [busy, setBusy] = React.useState(false);
  const [msg, setMsg] = React.useState<{ k: 'ok' | 'err'; t: string }>({ k: 'ok', t: '' });
  React.useEffect(() => { sessionInfo().then((u) => { setName((n) => n || u.name); setContact((c) => c || u.phone || u.email); }); }, []);

  async function send() {
    if (!name.trim()) return setMsg({ k: 'err', t: 'Please enter your name' });
    if (!message.trim()) return setMsg({ k: 'err', t: 'Please enter a message' });
    if (!contact.trim()) return setMsg({ k: 'err', t: 'Please fill all fields' });
    setBusy(true);
    const r = await sendContact({ full_name: name.trim().slice(0, 100), contact: contact.trim(), role, message: message.trim().slice(0, 2000) });
    setBusy(false);
    setMsg({ k: r.ok ? 'ok' : 'err', t: r.message });
    if (r.ok) { setName(''); setContact(''); setMessage(''); }
  }
  const chan = (label: string, bg: string, url: string, ink = '#fff') => (
    <Pressable key={label} onPress={() => open(url)} style={{ width: '48.5%', backgroundColor: bg, borderRadius: 14, padding: 14, alignItems: 'center' }}>
      <Text style={{ color: ink, fontWeight: '700', fontSize: 14.5 }}>{label}</Text>
    </Pressable>
  );
  return (
    <Page title="✉️ Get In Touch" sub="Farmers, buyers, investors, and partners — all welcome">
      <SectionTitle a="Frequently Asked" b="Questions" />
      {FAQ.map(([q, a], i) => (
        <Pressable key={q} onPress={() => setOpenIdx(openIdx === i ? -1 : i)} style={{ backgroundColor: CARD, borderWidth: 1, borderColor: BORDER, borderRadius: 12, padding: 14, marginBottom: 8 }}>
          <View style={{ flexDirection: 'row', justifyContent: 'space-between', gap: 8 }}>
            <Text style={{ fontWeight: '700', flex: 1 }}>{q}</Text><Text style={{ color: MUTED }}>{openIdx === i ? '▲' : '▼'}</Text>
          </View>
          {openIdx === i && <Text style={{ color: MUTED, fontSize: 13.5, lineHeight: 21, marginTop: 10 }}>{a}</Text>}
        </Pressable>
      ))}
      <View style={{ height: 16 }} />
      <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: 10, justifyContent: 'space-between', marginBottom: 12 }}>
        {chan('WhatsApp', '#25D366', 'https://wa.me/256755966690?text=Hi%20AgriBridge%2C%20I%20need%20help%20with...')}
        {chan('Facebook', '#1877F2', 'https://www.facebook.com/people/Agribridge-Agribrige/61572887219965')}
        {chan('Instagram', '#cc2366', 'https://www.instagram.com/agribrige')}
        {chan('Email Us', GREEN, 'mailto:agribrige@gmail.com?subject=AgriBridge%20Enquiry', '#0a1f0e')}
      </View>
      <Pressable onPress={() => open('tel:+256755966690')}><Text style={{ textAlign: 'center', color: GREEN, marginBottom: 6, fontWeight: '700' }}>📞 +256 755 966 690</Text></Pressable>
      <Text style={{ textAlign: 'center', color: MUTED, fontSize: 12.5, marginBottom: 16 }}>Or leave a message below — we reply within 24 hours</Text>
      <Card>
        <Text style={{ fontSize: 17, fontWeight: '800', marginBottom: 16 }}>Send a Message</Text>
        <Field label="Your Name" value={name} onChange={setName} placeholder="e.g. John Mukasa" />
        <Field label="Phone / Email" value={contact} onChange={setContact} placeholder="+256 7xx xxx xxx" />
        <Select label="I am a…" value={role} options={ROLES} onChange={setRole} />
        <Field label="Message" value={message} onChange={setMessage} placeholder="Tell us how we can help you…" multiline maxLength={2000} />
        <Notice kind={msg.k} text={msg.t} />
        <Btn title="Send Message 📤" onPress={send} busy={busy} />
      </Card>
    </Page>
  );
}
