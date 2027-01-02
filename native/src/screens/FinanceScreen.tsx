import React from 'react';
import { View } from 'react-native';
import { GREEN, MUTED } from '../config';
import { Text } from '../ui';
import { sendContact, sessionInfo } from '../api_info';
import { AMBER, Btn, Card, Field, Notice, Page, Select, SectionTitle, ServiceForm, Tag, sc } from '../infoKit';

type Mode = null | 'loan_inputs' | 'loan_advance' | 'dispute' | 'insure_weather' | 'insure_livestock' | 'sacco';

// Dispute, insurance and SACCO have no backend route on the website (they only show a message).
// Here they are sent to /api/contact so the AgriBridge team actually receives them.
function Enquiry({ mode, onClose }: { mode: Mode; onClose: () => void }) {
  const [f, setF] = React.useState<Record<string, string>>({});
  const [contact, setContact] = React.useState('');
  const [msg, setMsg] = React.useState<{ k: 'ok' | 'err'; t: string }>({ k: 'ok', t: '' });
  const [busy, setBusy] = React.useState(false);
  const [quote, setQuote] = React.useState('');
  React.useEffect(() => { sessionInfo().then((u) => setContact(u.email || u.phone)); }, []);
  const set = (k: string) => (v: string) => setF((p) => ({ ...p, [k]: v }));
  const g = (k: string, d = '') => f[k] ?? d;
  const ins = mode === 'insure_weather' || mode === 'insure_livestock';
  const title = mode === 'dispute' ? '⚖️ Report a Dispute' : mode === 'sacco' ? '👥 Create a SACCO Savings Group'
    : mode === 'insure_weather' ? '🌧️ Weather-Indexed Crop Insurance' : '🐄 Livestock Mortality Insurance';

  function getQuote() {
    const val = parseFloat(g('value'));
    if (!val) return setMsg({ k: 'err', t: 'Enter the value to insure' });
    setMsg({ k: 'ok', t: '' });
    setQuote('Quote Ready ✅\nPremium: UGX ' + Math.round(val * 0.025).toLocaleString() + '/season\nMax payout: UGX ' + Math.round(val * 0.8).toLocaleString() + '\nAuto MoMo payout within 48hrs');
  }
  async function submit() {
    let name = '', body = '';
    if (mode === 'dispute') {
      if (!g('ref').trim()) return setMsg({ k: 'err', t: 'Please enter your order reference' });
      name = 'Dispute ' + g('ref').trim();
      body = 'Dispute for order ' + g('ref').trim() + '. Reason: ' + g('reason', 'Wrong quantity received') + '. ' + g('desc');
    } else if (mode === 'sacco') {
      if (!g('name').trim()) return setMsg({ k: 'err', t: 'Please enter a group name' });
      name = g('name').trim();
      body = 'Create SACCO group "' + name + '". Focus: ' + g('crop', 'Maize') + '. District: ' + g('district', 'Kampala') + '. Weekly contribution UGX ' + g('contrib');
    } else {
      const val = parseFloat(g('value'));
      if (!val) return setMsg({ k: 'err', t: 'Enter the value to insure' });
      name = 'Insurance enquiry';
      body = title + ' — insure: ' + g('crop', 'Maize') + ', period: ' + g('period', 'Season A 2026 (March–June)') + ', value UGX ' + val.toLocaleString() + '. Quote premium UGX ' + Math.round(val * 0.025).toLocaleString();
    }
    if (!contact.trim()) return setMsg({ k: 'err', t: 'Add a phone or email we can reply to' });
    setBusy(true);
    const r = await sendContact({ full_name: name.slice(0, 80).padEnd(2, ' '), contact: contact.trim(), role: 'Farmer', message: body.slice(0, 2000) });
    setBusy(false);
    setMsg({ k: r.ok ? 'ok' : 'err', t: r.ok ? (mode === 'dispute' ? '⚖️ Dispute reported. We respond within 48 hours.' : 'Request sent to the AgriBridge team. We will contact you within 24 hours ✅') : r.message });
  }
  return (
    <Card border={GREEN}>
      <Text style={{ fontSize: 17, fontWeight: '800', marginBottom: 6 }}>{title}</Text>
      {mode === 'dispute' && <>
        <Text style={sc.desc}>AgriBridge mediates all disputes within 48 hours.</Text>
        <Field label="Order Reference" value={g('ref')} onChange={set('ref')} placeholder="e.g. AB-2026-XXXXX" />
        <Select label="Dispute Reason" value={g('reason', 'Wrong quantity received')} onChange={set('reason')} options={['Wrong quantity received', 'Fake or low quality produce', 'Payment not received', 'Animal health problem after sale', 'Delivery not made', 'Other']} />
        <Field label="Description" value={g('desc')} onChange={set('desc')} placeholder="Describe what happened…" multiline />
      </>}
      {ins && <>
        <Text style={sc.desc}>Powered by Pula Advisors — Uganda's leading agri insurer</Text>
        <Select label="What to Insure" value={g('crop', 'Maize')} onChange={set('crop')} options={['Maize', 'Tomatoes', 'Coffee', 'Vanilla', 'Cattle', 'Broiler Chickens', 'Tilapia Fish']} />
        <Select label="Coverage Period" value={g('period', 'Season A 2026 (March–June)')} onChange={set('period')} options={['Season A 2026 (March–June)', 'Season B 2026 (Aug–Nov)', 'Full Year 2026']} />
        <Field label="Value to insure (UGX)" value={g('value')} onChange={set('value')} placeholder="e.g. 2000000" keyboard="numeric" />
        {!!quote && <Card border={GREEN}><Text style={{ color: GREEN, lineHeight: 20 }}>{quote}</Text></Card>}
        <View style={{ marginBottom: 10 }}><Btn title="Get Quote" onPress={getQuote} /></View>
      </>}
      {mode === 'sacco' && <>
        <Field label="Group Name" value={g('name')} onChange={set('name')} placeholder="e.g. Mbarara Coffee Farmers SACCO" />
        <Select label="Focus Crop / Animal" value={g('crop', 'Maize')} onChange={set('crop')} options={['Maize', 'Coffee', 'Cattle', 'Tomatoes', 'Mixed farming']} />
        <Select label="Your District" value={g('district', 'Kampala')} onChange={set('district')} options={['Kampala', 'Wakiso', 'Mbarara', 'Gulu', 'Jinja', 'Mbale']} />
        <Field label="Weekly contribution per member (UGX)" value={g('contrib')} onChange={set('contrib')} placeholder="e.g. 20000" keyboard="numeric" />
      </>}
      <Field label="Your phone or email (so we can reply)" value={contact} onChange={setContact} />
      <Notice kind={msg.k} text={msg.t} />
      <View style={{ flexDirection: 'row', gap: 10 }}>
        <View style={{ flex: 1 }}><Btn title={mode === 'dispute' ? 'Submit Dispute ⚖️' : mode === 'sacco' ? 'Create Group 👥' : ins ? 'Request Insurance' : 'Send'} onPress={submit} busy={busy} color={ins ? AMBER : GREEN} /></View>
        <Btn title="Close" onPress={onClose} outline color={MUTED} />
      </View>
    </Card>
  );
}

export default function FinanceScreen({ navigation, route }: any) {
  const [mode, setMode] = React.useState<Mode>(null);
  const [toast, setToast] = React.useState('');
  const card = (tag: string, tagColor: string | undefined, title: string, desc: string, btn: string, onPress: () => void, btnColor?: string, icon?: string) => (
    <Card>
      {!!icon && <Text style={{ fontSize: 30, marginBottom: 8 }}>{icon}</Text>}
      {!!tag && <Tag text={tag} color={tagColor} />}
      <Text style={sc.title}>{title}</Text>
      <Text style={sc.desc}>{desc}</Text>
      <Btn title={btn} onPress={onPress} color={btnColor} />
    </Card>
  );
  return (
    <Page title="💰 Finance Hub" sub="Microloans, crop insurance, escrow protection and farmer savings groups"
      right={<Btn title="⚖️ Report Dispute" color="#e53935" ink="#fff" onPress={() => setMode('dispute')} />}>
      <Card border={GREEN} style={{ alignItems: 'center' }}>
        <Text style={{ fontSize: 12.5, color: MUTED, fontWeight: '600', marginBottom: 8 }}>YOUR AGRIBRIDGE CREDIT SCORE</Text>
        <View style={{ width: 100, height: 100, borderRadius: 50, borderWidth: 6, borderColor: GREEN, alignItems: 'center', justifyContent: 'center', marginBottom: 10 }}>
          <Text style={{ fontSize: 29, fontWeight: '800', color: GREEN }}>72</Text>
          <Text style={{ fontSize: 10, color: MUTED }}>/ 100</Text>
        </View>
        <Text style={{ fontSize: 13, color: GREEN, fontWeight: '700' }}>Good — Loan Eligible ✅</Text>
        <Text style={{ fontSize: 12, color: MUTED, marginTop: 4 }}>Built from your AgriBridge transaction history</Text>
      </Card>
      {!!toast && <Notice kind="ok" text={toast} />}
      {mode && (mode === 'loan_inputs' || mode === 'loan_advance') && <ServiceForm key={mode} formKey={mode} onClose={() => setMode(null)} />}
      {mode && mode !== 'loan_inputs' && mode !== 'loan_advance' && <Enquiry key={mode} mode={mode} onClose={() => setMode(null)} />}
      {card('Input Financing', undefined, '🌱 Seeds and Fertilizer Loan', 'Buy quality inputs now, pay after harvest. No collateral needed. From UGX 50,000 to 2,000,000.', 'Apply Now', () => setMode('loan_inputs'))}
      {card('Harvest Advance', AMBER, '📦 Pre-Sell Your Harvest', 'Buyer pre-pays 30% of order value. You get working capital immediately before harvest.', 'Request Advance', () => setMode('loan_advance'), AMBER)}
      {card('Escrow', undefined, '🛡️ Automatic Escrow', 'All orders above UGX 500,000 are automatically escrow-protected. Released on delivery confirmation.', 'Learn More', () => setToast('Escrow is automatic on all orders above UGX 500,000 ✅'))}
      <View style={{ height: 8 }} />
      <SectionTitle a="🌧️ Crop and" b="Livestock Insurance" />
      {card('', undefined, 'Weather-Indexed Crop Insurance', 'If rainfall falls below threshold, you get paid automatically via MoMo. No claim forms. From UGX 15,000/season.', 'Get Insured', () => setMode('insure_weather'), undefined, '🌧️')}
      {card('', undefined, 'Livestock Mortality Insurance', 'AI Animal Doctor diagnosis is your proof. Insurer pays within 3 days. From UGX 25,000/animal/season.', 'Get Insured', () => setMode('insure_livestock'), undefined, '🐄')}
      {card('', undefined, 'SACCO Savings Group', 'Pool money with other farmers. Buy inputs cheaper. Access group loans banks gladly give.', 'Start Group', () => setMode('sacco'), undefined, '👥')}
    </Page>
  );
}
