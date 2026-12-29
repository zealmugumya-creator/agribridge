import React from 'react';
import { View } from 'react-native';
import { Text } from '../ui';
import { Btn, Card, Field, Notice, Page, SectionTitle, Select, Tag, sc } from '../infoKit';
import { sendContact, CONTACT_FALLBACK } from '../api_info';

const WHY = [
  ['🚚', 'Early Morning Delivery', 'Fresh produce by 5:30AM before your kitchen opens'],
  ['⚙️', 'Pre-Cut & Packed', 'Beef cuts, dressed chicken, chopped vegetables — kitchen-ready'],
  ['🧾', 'Monthly Invoicing', 'One invoice per month — 30-day terms for approved accounts'],
  ['✅', 'KCCA & UNBS Certified', 'All processed products certified for hotel and restaurant service'],
  ['🔄', 'Standing Orders', 'Set a weekly order once — we deliver automatically'],
  ['💰', 'Wholesale Pricing', 'B2B prices 10–20% below retail for approved accounts'],
  ['🏪', 'Supermarket Consignment', 'AgriBridge branded products on consignment — pay only for what sells'],
];
const PRODUCTS = [
  'Beef Cuts (Mixed) — Grade A', 'Whole Dressed Chicken (1.5kg avg)', 'Chicken Breast (1kg packs)', 'Chicken Drumsticks (1kg packs)',
  'Tilapia Fillets (500g packs)', 'Maize Flour (5kg bags)', 'Pasteurised Milk (500ml bottles)', 'Mixed Vegetables (5kg trays)',
  'Tomatoes Grade A (10kg boxes)', 'Onions (25kg bags)', 'Irish Potato (50kg bags)', 'Raw Honey (1kg jars)',
];
const PAY = ['30-Day Invoice', 'MTN Mobile Money', 'Bank Transfer'];

export default function B2BScreen() {
  const [name, setName] = React.useState('');
  const [contact, setContact] = React.useState('');
  const [date, setDate] = React.useState('');
  const [product, setProduct] = React.useState(PRODUCTS[0]);
  const [qty, setQty] = React.useState('');
  const [pay, setPay] = React.useState(PAY[0]);
  const [notes, setNotes] = React.useState('');
  const [busy, setBusy] = React.useState(false);
  const [msg, setMsg] = React.useState<{ kind: 'ok' | 'err'; text: string } | null>(null);

  async function submit() {
    if (!name.trim() || !contact.trim() || !qty.trim()) { setMsg({ kind: 'err', text: 'Please fill business name, phone/email and quantity.' }); return; }
    setBusy(true); setMsg(null);
    try {
      const r = await sendContact({
        full_name: name.trim(), contact: contact.trim(), role: 'B2B bulk order',
        message: `Bulk order: ${qty} x ${product}. Delivery date: ${date || 'not set'}. Payment: ${pay}. Notes: ${notes || '-'}`,
      });
      setMsg(r.ok ? { kind: 'ok', text: r.message } : { kind: 'err', text: r.message || CONTACT_FALLBACK });
      if (r.ok) { setQty(''); setNotes(''); }
    } catch { setMsg({ kind: 'err', text: CONTACT_FALLBACK }); }
    setBusy(false);
  }

  return (
    <Page title="🏢 B2B Business Portal" sub="Hotels · Restaurants · Supermarkets · Schools · NGOs — bulk orders and invoicing">
      <SectionTitle a="Why B2B with" b="AgriBridge?" />
      {WHY.map(([ic, t, d]) => (
        <Card key={t}>
          <Text style={{ fontSize: 26, marginBottom: 6 }}>{ic}</Text>
          <Text style={sc.title}>{t}</Text>
          <Text style={sc.desc}>{d}</Text>
        </Card>
      ))}
      <SectionTitle a="Place a" b="Bulk Order" />
      <Card>
        <Tag text="We confirm by phone within 24 hours" />
        <View style={{ height: 10 }} />
        <Field label="Business Name" value={name} onChange={setName} placeholder="e.g. Serena Kitchen" />
        <Field label="Phone or email" value={contact} onChange={setContact} placeholder="07… or name@company.com" />
        <Field label="Delivery date" value={date} onChange={setDate} placeholder="e.g. 2027-01-05" />
        <Select label="Product" value={product} options={PRODUCTS} onChange={setProduct} />
        <Field label="Quantity (with unit)" value={qty} onChange={setQty} placeholder="e.g. 50 kg" />
        <Select label="Payment Method" value={pay} options={PAY} onChange={setPay} />
        <Field label="Special instructions" value={notes} onChange={setNotes} multiline />
        {msg && <Notice kind={msg.kind} text={msg.text} />}
        <Btn title="Place Bulk Order 🛒" onPress={submit} busy={busy} />
      </Card>
    </Page>
  );
}
