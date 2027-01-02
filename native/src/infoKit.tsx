import React from 'react';
import { Linking, Pressable, ScrollView, StyleSheet, View } from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';
import { BG, BORDER, CARD, DANGER, GREEN, INK, MUTED, TEXT } from './config';
import { Text, TextInput } from './ui';

export const AMBER = '#ffb300';
export const open = (url: string) => Linking.openURL(url).catch(() => {});

export function Page({ title, sub, right, children }: { title: string; sub?: string; right?: React.ReactNode; children: React.ReactNode }) {
  return (
    <SafeAreaView style={{ flex: 1, backgroundColor: BG }} edges={['bottom']}>
      <ScrollView contentContainerStyle={{ paddingBottom: 40 }} keyboardShouldPersistTaps="handled">
        <View style={s.header}>
          <View style={{ flex: 1 }}>
            <Text style={s.h2}>{title}</Text>
            {!!sub && <Text style={s.sub}>{sub}</Text>}
          </View>
          {right}
        </View>
        <View style={{ padding: 16 }}>{children}</View>
      </ScrollView>
    </SafeAreaView>
  );
}

export function Card({ children, border = BORDER, style }: { children: React.ReactNode; border?: string; style?: any }) {
  return <View style={[s.card, { borderColor: border }, style]}>{children}</View>;
}

export function SectionTitle({ a, b }: { a: string; b: string }) {
  return <Text style={s.sectionTitle}>{a} <Text style={{ color: GREEN }}>{b}</Text></Text>;
}

export function Tag({ text, color = GREEN }: { text: string; color?: string }) {
  return <View style={[s.tag, { borderColor: color }]}><Text style={{ color, fontSize: 11, fontWeight: '700' }}>{text}</Text></View>;
}

export function Btn({ title, onPress, color = GREEN, ink = INK, busy, disabled, outline }: {
  title: string; onPress: () => void; color?: string; ink?: string; busy?: boolean; disabled?: boolean; outline?: boolean;
}) {
  return (
    <Pressable onPress={onPress} disabled={busy || disabled}
      style={({ pressed }) => [s.btn, outline ? { borderWidth: 1.5, borderColor: color } : { backgroundColor: color }, (busy || disabled) && { opacity: 0.5 }, pressed && { opacity: 0.8 }]}>
      <Text style={{ color: outline ? color : ink, fontWeight: '700', fontSize: 14 }}>{busy ? 'Sending…' : title}</Text>
    </Pressable>
  );
}

export function Field({ label, value, onChange, placeholder, keyboard, multiline, maxLength }: {
  label: string; value: string; onChange: (v: string) => void; placeholder?: string;
  keyboard?: 'default' | 'numeric' | 'phone-pad' | 'email-address'; multiline?: boolean; maxLength?: number;
}) {
  return (
    <View style={{ marginBottom: 12 }}>
      <Text style={s.label}>{label}</Text>
      <TextInput value={value} onChangeText={onChange} placeholder={placeholder} keyboardType={keyboard} maxLength={maxLength}
        multiline={multiline} autoCapitalize={keyboard === 'email-address' ? 'none' : 'sentences'}
        style={[s.input, multiline && { minHeight: 90, textAlignVertical: 'top' }]} />
    </View>
  );
}

export function Select({ label, value, options, onChange }: { label: string; value: string; options: string[]; onChange: (v: string) => void }) {
  return (
    <View style={{ marginBottom: 12 }}>
      <Text style={s.label}>{label}</Text>
      <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: 6 }}>
        {options.map((o) => {
          const on = o === value;
          return (
            <Pressable key={o} onPress={() => onChange(o)} style={[s.chip, on && { backgroundColor: GREEN, borderColor: GREEN }]}>
              <Text style={{ fontSize: 12.5, color: on ? INK : TEXT, fontWeight: on ? '700' : '400' }}>{o}</Text>
            </Pressable>
          );
        })}
      </View>
    </View>
  );
}

export function Tabs({ items, value, onChange }: { items: { k: string; label: string }[]; value: string; onChange: (k: string) => void }) {
  return (
    <ScrollView horizontal showsHorizontalScrollIndicator={false} style={s.tabs} contentContainerStyle={{ paddingHorizontal: 12 }}>
      {items.map((t) => (
        <Pressable key={t.k} onPress={() => onChange(t.k)} style={[s.tab, value === t.k && { borderBottomColor: GREEN }]}>
          <Text style={{ fontSize: 13.5, fontWeight: '700', color: value === t.k ? GREEN : MUTED }}>{t.label}</Text>
        </Pressable>
      ))}
    </ScrollView>
  );
}

export function Notice({ kind, text }: { kind: 'ok' | 'err'; text: string }) {
  if (!text) return null;
  const c = kind === 'ok' ? GREEN : DANGER;
  return (
    <View style={{ borderWidth: 1, borderColor: c, borderRadius: 10, padding: 10, marginBottom: 12, backgroundColor: c + '18' }}>
      <Text style={{ color: c, fontSize: 13 }}>{text}</Text>
    </View>
  );
}

export function Row({ a, b, bColor }: { a: string; b: string; bColor?: string }) {
  return (
    <View style={s.row}>
      <Text style={{ color: MUTED, fontSize: 13 }}>{a}</Text>
      <Text style={{ fontSize: 13, fontWeight: '700', color: bColor || TEXT, flexShrink: 1, textAlign: 'right' }}>{b}</Text>
    </View>
  );
}

export function Bullets({ items }: { items: string[] }) {
  return <View>{items.map((i) => <Text key={i} style={{ color: MUTED, fontSize: 13, lineHeight: 24 }}>{i}</Text>)}</View>;
}

export const sc = {
  desc: { color: MUTED, fontSize: 13, lineHeight: 19, marginBottom: 12 } as any,
  title: { fontWeight: '700', fontSize: 15, marginBottom: 6 } as any,
};

const s = StyleSheet.create({
  header: { backgroundColor: '#07170e', borderBottomWidth: 1, borderBottomColor: BORDER, padding: 18, paddingTop: 26, flexDirection: 'row', gap: 12, alignItems: 'flex-start' },
  h2: { fontSize: 30, fontWeight: '800' },
  sub: { color: MUTED, fontSize: 17, marginTop: 6, lineHeight: 25 },
  card: { backgroundColor: CARD, borderWidth: 1, borderRadius: 14, padding: 16, marginBottom: 12 },
  sectionTitle: { fontSize: 18, fontWeight: '800', marginBottom: 14 },
  tag: { alignSelf: 'flex-start', borderWidth: 1, borderRadius: 20, paddingHorizontal: 8, paddingVertical: 2, marginBottom: 8 },
  btn: { borderRadius: 10, paddingVertical: 11, paddingHorizontal: 16, alignItems: 'center', justifyContent: 'center' },
  label: { fontSize: 12.5, color: MUTED, marginBottom: 5, fontWeight: '600' },
  input: { backgroundColor: BG, borderWidth: 1, borderColor: BORDER, borderRadius: 10, paddingHorizontal: 12, paddingVertical: 10, fontSize: 14 },
  chip: { borderWidth: 1, borderColor: BORDER, borderRadius: 20, paddingHorizontal: 12, paddingVertical: 7, backgroundColor: BG },
  tabs: { backgroundColor: '#0a1610', borderBottomWidth: 1, borderBottomColor: BORDER, flexGrow: 0 },
  tab: { paddingHorizontal: 12, paddingVertical: 12, borderBottomWidth: 2, borderBottomColor: 'transparent' },
  row: { flexDirection: 'row', justifyContent: 'space-between', paddingVertical: 6, gap: 10, borderBottomWidth: 1, borderBottomColor: BORDER },
});

// ---- Service request form (website SVC_FORMS) ----
import { sendServiceRequest, sessionInfo, ServiceKind } from './api_info';

export type SvcField = { k: string; label: string; ph?: string; num?: boolean; date?: boolean; opts?: string[]; amount?: boolean };
export const SVC_FORMS: Record<string, { kind: ServiceKind; provider?: string; title: string; ok: string; fields: SvcField[] }> = {
  cold_storage: { kind: 'cold_storage', title: '📅 Book Cold Storage', ok: 'Booking request sent. The facility will confirm by SMS within 2 hours.', fields: [
    { k: 'product', label: 'What are you storing?', ph: 'e.g. Tomatoes' },
    { k: 'pallets', label: 'Number of pallets', num: true, ph: 'e.g. 10' },
    { k: 'start_date', label: 'Start date (YYYY-MM-DD)', date: true, ph: '2027-01-15' },
    { k: 'days', label: 'How many days?', num: true, ph: 'e.g. 7' }] },
  refrigerated_transport: { kind: 'refrigerated_transport', title: '🚛 Book Refrigerated Transport', ok: 'Request sent. The driver will call you within 30 minutes.', fields: [
    { k: 'pickup', label: 'Pickup location', ph: 'e.g. Mbarara town' },
    { k: 'destination', label: 'Delivery location', ph: 'e.g. Nakasero Market, Kampala' },
    { k: 'cargo', label: 'What are you moving?', ph: 'e.g. Matooke' },
    { k: 'weight_tonnes', label: 'Weight (tonnes)', num: true, ph: 'e.g. 3' },
    { k: 'pickup_date', label: 'Pickup date (YYYY-MM-DD)', date: true, ph: '2027-01-15' }] },
  loan_inputs: { kind: 'loan', provider: 'Seeds & Fertilizer Loan', title: '🌱 Seeds & Fertilizer Loan', ok: 'Application received. Emata will call you within 24 hours.', fields: [
    { k: 'input_type', label: 'What inputs do you need?', opts: ['Seeds', 'Fertilizer', 'Pesticides', 'Animal vaccines'] },
    { k: 'amount', label: 'Amount (UGX)', num: true, ph: 'e.g. 500000', amount: true },
    { k: 'repayment_date', label: 'Repayment date (YYYY-MM-DD)', date: true, ph: '2027-06-30' }] },
  loan_advance: { kind: 'loan', provider: 'Harvest Advance', title: '📦 Harvest Advance', ok: 'Application received. Emata will call you within 24 hours.', fields: [
    { k: 'listing', label: 'Listing name or ID', ph: 'e.g. Maize - 500kg' },
    { k: 'harvest_date', label: 'Expected harvest date (YYYY-MM-DD)', date: true, ph: '2027-03-01' },
    { k: 'amount', label: 'Advance amount (UGX)', num: true, ph: 'Max 30% of order value', amount: true }] },
};

export function ServiceForm({ formKey, provider, onClose }: { formKey: string; provider?: string; onClose: () => void }) {
  const cfg = SVC_FORMS[formKey];
  const [v, setV] = React.useState<Record<string, string>>(() => {
    const o: Record<string, string> = {};
    cfg.fields.forEach((f) => { if (f.opts) o[f.k] = f.opts[0]; });
    return o;
  });
  const [name, setName] = React.useState('');
  const [phone, setPhone] = React.useState('');
  const [notes, setNotes] = React.useState('');
  const [err, setErr] = React.useState('');
  const [ok, setOk] = React.useState('');
  const [busy, setBusy] = React.useState(false);
  React.useEffect(() => { sessionInfo().then((u) => { setName(u.name); setPhone(u.phone); }); }, []);
  const set = (k: string) => (x: string) => setV((p) => ({ ...p, [k]: x }));
  async function submit() {
    setErr('');
    const details: Record<string, any> = {};
    let amount: number | null = null;
    for (const f of cfg.fields) {
      const val = (v[f.k] || '').trim();
      if (!val) return setErr('Please fill in: ' + f.label);
      if (f.num) {
        const n = Number(val);
        if (!(n > 0)) return setErr(f.label + ' must be more than 0');
        details[f.k] = n; if (f.amount) amount = n;
      } else details[f.k] = val;
    }
    if (!name.trim()) return setErr('Please enter your name');
    if (phone.replace(/\D/g, '').length < 9) return setErr('Please enter a valid phone number');
    if (notes.trim()) details.notes = notes.trim();
    setBusy(true);
    const r = await sendServiceRequest({ kind: cfg.kind, provider_name: provider || cfg.provider || '', requester_name: name.trim(), requester_phone: phone.trim(), amount_ugx: amount, details });
    setBusy(false);
    if (r.ok) setOk('✅ ' + cfg.ok + ' (Ref ' + r.ref + ')'); else setErr(r.message);
  }
  return (
    <Card border={GREEN}>
      <Text style={{ fontSize: 17, fontWeight: '800', marginBottom: 4 }}>{cfg.title}</Text>
      {!!provider && <Text style={{ color: MUTED, fontSize: 12.5, marginBottom: 10 }}>For: {provider}</Text>}
      {cfg.fields.map((f) => f.opts
        ? <Select key={f.k} label={f.label} value={v[f.k]} options={f.opts} onChange={set(f.k)} />
        : <Field key={f.k} label={f.label} value={v[f.k] || ''} onChange={set(f.k)} placeholder={f.ph} keyboard={f.num ? 'numeric' : 'default'} />)}
      <Field label="Your name" value={name} onChange={setName} maxLength={80} />
      <Field label="Phone number" value={phone} onChange={setPhone} placeholder="e.g. 0771 234 567" keyboard="phone-pad" />
      <Field label="Notes (optional)" value={notes} onChange={setNotes} maxLength={300} />
      <Notice kind="err" text={err} />
      <Notice kind="ok" text={ok} />
      <View style={{ flexDirection: 'row', gap: 10 }}>
        {!ok && <View style={{ flex: 1 }}><Btn title="Send request 📤" onPress={submit} busy={busy} /></View>}
        <View style={{ flex: ok ? 1 : 0 }}><Btn title={ok ? 'Done' : 'Cancel'} onPress={onClose} outline color={MUTED} /></View>
      </View>
    </Card>
  );
}
