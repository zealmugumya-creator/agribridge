import React, { useMemo, useState } from 'react';
import { Image, Pressable, ScrollView, StyleSheet, View } from 'react-native';
import { BG, BORDER, CARD, GREEN, INK, MUTED } from '../config';
import { Text } from '../ui';

type Crop = { name: string; emoji: string; cat: 'staple' | 'vegetable' | 'fruit' | 'cash'; img: string; price: string; unit: string; season: string; districts: string; desc: string };
const C = (name: string, emoji: string, cat: Crop['cat'], img: string, price: string, unit: string, season: string, districts: string, desc: string): Crop => ({ name, emoji, cat, img, price, unit, season, districts, desc });
// Mirrors UGANDA_CROPS in static/index.html
const CROPS: Crop[] = [
  C('Matooke', '🍌', 'staple', '1603833665858-e61d17a86224', '800–1,500', 'bunch', 'Year-round', 'Mbarara, Bushenyi, Kabale', "Uganda's beloved cooking banana — the national staple food"),
  C('Maize', '🌽', 'staple', '1560493676-696fc1c5d2bf', '600–900', 'kg', 'Mar–Jun, Aug–Nov', 'Eastern & Northern Uganda', 'Main cereal crop; used for posho and animal feed'),
  C('Cassava', '🥔', 'staple', '1612257999756-2d43c78397ee', '400–700', 'kg', 'Year-round', 'Lango, Northern Uganda', 'Drought-resistant root crop; second most important staple'),
  C('Sweet Potato', '🍠', 'staple', '1598170845058-32b9d6a5da37', '500–800', 'kg', 'Year-round', 'Southwestern Uganda', 'Nutritious orange-fleshed varieties rich in Vitamin A'),
  C('Irish Potato', '🥔', 'staple', '1518977676601-b53f82aba655', '800–1,200', 'kg', 'Mar–Jun, Sep–Dec', 'Kabale, Kisoro, Mbale', "Highland potato grown in Uganda's cool mountainous regions"),
  C('Millet', '🌾', 'staple', '1625246174804-de40b2fae23d', '1,200–1,800', 'kg', 'Apr–Aug', 'Northern & Eastern Uganda', 'Used for atap and local waragi brew'),
  C('Rice', '🍚', 'staple', '1586201375761-83865001e31c', '2,500–3,500', 'kg', 'Mar–Jul, Sep–Jan', 'Bugiri, Iganga, Pallisa', 'Grown in wetlands; increasingly popular urban food'),
  C('Tomatoes', '🍅', 'vegetable', '1546094096-0df4bcaaa337', '1,000–2,500', 'kg', 'Jan–Mar, Jun–Sep', 'Mpigi, Buikwe, Kayunga', 'Most widely traded vegetable in Ugandan markets'),
  C('Cabbage', '🥬', 'vegetable', '1551754655-9e95b9a0c3e3', '500–1,000', 'head', 'Year-round', 'Kabale, Kisoro, Ntungamo', "Cool-season vegetable from Uganda's highland areas"),
  C('Onions', '🧅', 'vegetable', '1618512496248-a07fe83aa8cb', '1,500–3,000', 'kg', 'Dec–Mar', 'Kasese, Kabarole, Kabale', 'Essential kitchen ingredient with high year-round demand'),
  C('Carrots', '🥕', 'vegetable', '1447955275775-3cd6b8f6c5e8', '800–1,500', 'kg', 'Year-round (highlands)', 'Kisoro, Kabale', 'Highland vegetable with growing urban demand'),
  C('Peppers', '🌶️', 'vegetable', '1583119022894-919a68a3d0e3', '2,000–4,000', 'kg', 'Year-round', 'Central Uganda', 'Hot and sweet peppers for local and export markets'),
  C('Mango', '🥭', 'fruit', '1553279768-865429fa0078', '200–500', 'kg', 'Oct–Jan', 'Soroti, Kumi, Butaleja', 'Uganda has 20+ mango varieties; high export potential'),
  C('Pineapple', '🍍', 'fruit', '1490474418585-ba9bad8fd0ea', '800–1,500', 'piece', 'Year-round', 'Kayunga, Mukono, Luwero', 'Smooth Cayenne variety dominates; processed for juice export'),
  C('Avocado', '🥑', 'fruit', '1601039641847-7857b994d704', '500–1,200', 'kg', 'Feb–May, Jul–Oct', 'Western Uganda, Buganda', 'Fast-growing export crop with high European demand'),
  C('Passion Fruit', '🍈', 'fruit', '1544735716-392fe2489ffa', '3,000–5,000', 'kg', 'Year-round', 'Kabale, Kisoro, Mbarara', 'Purple & yellow varieties; major juice export product'),
  C('Coffee', '☕', 'cash', '1447933601403-0c6688de566e', '8,000–15,000', 'kg', 'Oct–Feb', 'Bugisu, Rwenzori, Masaka', "Uganda's #1 export — Robusta & Arabica for world markets"),
  C('Vanilla', '🌿', 'cash', '1617634975995-b2fa8bcf2f20', '50,000–200,000', 'kg', 'Jun–Aug', 'Mbarara, Kasese, Mukono', "Premium spice — Uganda is world's top 3 vanilla exporter"),
  C('Cocoa', '🍫', 'cash', '1606312619070-d48b4c652a52', '5,000–8,000', 'kg', 'Mar–Jun, Oct–Feb', 'Bundibugyo, Masindi', 'Fast-growing export crop with premium organic potential'),
  C('Groundnuts', '🥜', 'cash', '1567892514-e441cdad1c9c', '3,000–5,000', 'kg', 'Mar–Jul, Sep–Dec', 'Eastern & Northern Uganda', 'Important protein source and oil crop; widely traded'),
  C('Soybeans', '🫘', 'cash', '1628771065518-0d82f1938462', '2,000–3,500', 'kg', 'Mar–Jul', 'Masindi, Lira, Hoima', 'Protein-rich legume; animal feed and cooking oil'),
  C('Sugarcane', '🎋', 'cash', '1541123437800-99a8c63d0d8e', '50,000–80,000', 'tonne', 'Year-round', 'Jinja, Iganga, Lugazi', 'Processed into sugar at major mills; byproducts for ethanol'),
];
const FILTERS: [string, string][] = [['all', 'All Crops'], ['staple', 'Staples'], ['vegetable', 'Vegetables'], ['fruit', 'Fruits'], ['cash', 'Cash Crops']];
const CAT_LABEL: Record<string, string> = { staple: 'Staple', vegetable: 'Vegetable', fruit: 'Fruit', cash: 'Cash Crop' };
const CAT_COLOR: Record<string, string> = { staple: '#FFA726', vegetable: '#17E06B', fruit: '#ff7a8a', cash: '#64B5F6' };

const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
const CAL: [string, string[]][] = [
  ['Maize', ['P', 'P', 'G', 'G', 'H', 'H', 'P', 'G', 'G', 'H', 'H', '_']],
  ['Beans', ['_', 'P', 'P', 'G', 'H', '_', 'P', 'P', 'G', 'H', '_', '_']],
  ['Cassava', ['P', 'P', 'P', 'G', 'G', 'G', 'G', 'G', 'G', 'G', 'H', 'H']],
  ['Tomatoes', ['P', 'G', 'H', 'H', '_', 'P', 'G', 'H', 'H', '_', '_', '_']],
  ['Irish Potato', ['_', '_', 'P', 'G', 'H', '_', '_', 'P', 'G', 'H', '_', '_']],
  ['Coffee', ['_', '_', '_', '_', '_', '_', '_', '_', 'G', 'H', 'H', 'H']],
  ['Vanilla', ['_', '_', '_', '_', '_', 'H', 'H', '_', '_', '_', '_', '_']],
  ['Groundnuts', ['_', '_', 'P', 'G', 'G', 'H', 'P', 'G', 'G', 'H', '_', '_']],
];
const CAL_COLOR: Record<string, string> = { P: '#1a7a3a', G: '#8a6a00', H: '#c0392b', _: 'transparent' };
const CAL_TEXT: Record<string, string> = { P: '🌱', G: '🌿', H: '🌾', _: '' };

function CropCard({ c }: { c: Crop }) {
  const [bad, setBad] = useState(false);
  return (
    <View style={s.card}>
      {bad ? <View style={s.emojiBg}><Text style={{ fontSize: 56 }}>{c.emoji}</Text></View>
        : <Image source={{ uri: `https://images.unsplash.com/photo-${c.img}?auto=format&fit=crop&w=400&h=220&q=75` }} style={s.img} onError={() => setBad(true)} />}
      <View style={{ padding: 12, gap: 2 }}>
        <Text style={s.name}>{c.name}</Text>
        <Text style={[s.cat, { color: CAT_COLOR[c.cat], borderColor: CAT_COLOR[c.cat] }]}>{CAT_LABEL[c.cat]}</Text>
        <Text style={s.desc}>{c.desc}</Text>
        <Text style={s.price}>UGX {c.price} <Text style={s.unit}>/ {c.unit}</Text></Text>
        <Text style={s.meta}>📍 {c.districts}</Text>
        <Text style={s.meta}>📅 {c.season}</Text>
      </View>
    </View>
  );
}

export default function CropsScreen(_: any) {
  const [f, setF] = useState('all');
  const list = useMemo(() => (f === 'all' ? CROPS : CROPS.filter((c) => c.cat === f)), [f]);
  return (
    <ScrollView style={{ flex: 1, backgroundColor: BG }} contentContainerStyle={{ padding: 14, paddingBottom: 40 }}>
      <Text style={s.h2}>🌿 Uganda's Farm Produce</Text>
      <Text style={s.sub}>35+ crops grown across Uganda's fertile regions — prices, seasons & districts</Text>
      <ScrollView horizontal showsHorizontalScrollIndicator={false} contentContainerStyle={{ gap: 8, paddingVertical: 12 }}>
        {FILTERS.map(([k, l]) => (
          <Pressable key={k} style={[s.chip, f === k && s.chipOn]} onPress={() => setF(k)}><Text style={[s.chipT, f === k && { color: INK }]}>{l}</Text></Pressable>
        ))}
      </ScrollView>
      {list.map((c) => <CropCard key={c.name} c={c} />)}

      <View style={s.calBox}>
        <Text style={{ fontWeight: '800', fontSize: 16, marginBottom: 4 }}>🗓️ Uganda Planting Calendar</Text>
        <Text style={{ fontSize: 12.5, color: MUTED, marginBottom: 14 }}>Season A: March–May · Season B: August–October</Text>
        <ScrollView horizontal showsHorizontalScrollIndicator>
          <View>
            <View style={s.row}>
              <Text style={[s.cellH, { width: 100, textAlign: 'left' }]}>Crop</Text>
              {MONTHS.map((m) => <Text key={m} style={[s.cellH, { width: 44 }]}>{m}</Text>)}
            </View>
            {CAL.map(([crop, ms]) => (
              <View key={crop} style={s.row}>
                <Text style={[s.cell, { width: 100, fontWeight: '600', textAlign: 'left' }]}>{crop}</Text>
                {ms.map((m, i) => <Text key={i} style={[s.cell, { width: 44, backgroundColor: CAL_COLOR[m] + (m === '_' ? '' : '22') }]}>{CAL_TEXT[m]}</Text>)}
              </View>
            ))}
          </View>
        </ScrollView>
        <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: 16, marginTop: 12 }}>
          <Text style={s.leg}>🟢 Planting</Text><Text style={s.leg}>🟡 Growing</Text><Text style={s.leg}>🔴 Harvest</Text><Text style={[s.leg, { color: MUTED }]}>⬜ Off Season</Text>
        </View>
      </View>
    </ScrollView>
  );
}

const s = StyleSheet.create({
  h2: { fontSize: 30, fontWeight: '800', backgroundColor: '#07170e', marginHorizontal: -14, paddingHorizontal: 14, paddingTop: 24 },
  sub: { color: MUTED, fontSize: 17, lineHeight: 24, backgroundColor: '#07170e', marginHorizontal: -14, paddingHorizontal: 14, paddingTop: 6, paddingBottom: 18, borderBottomWidth: 1, borderBottomColor: BORDER, marginBottom: 18 },
  chip: { paddingHorizontal: 14, paddingVertical: 8, borderRadius: 20, backgroundColor: CARD, borderWidth: 1, borderColor: BORDER },
  chipOn: { backgroundColor: GREEN, borderColor: GREEN },
  chipT: { fontSize: 13, fontWeight: '700', color: MUTED },
  card: { backgroundColor: CARD, borderWidth: 1, borderColor: BORDER, borderRadius: 16, overflow: 'hidden', marginBottom: 14 },
  img: { width: '100%', height: 150, backgroundColor: '#0f1d14' },
  emojiBg: { width: '100%', height: 150, backgroundColor: '#0f1d14', alignItems: 'center', justifyContent: 'center' },
  name: { fontSize: 17, fontWeight: '800' },
  cat: { alignSelf: 'flex-start', fontSize: 11, fontWeight: '800', borderWidth: 1, borderRadius: 10, paddingHorizontal: 8, paddingVertical: 2, overflow: 'hidden', marginVertical: 3 },
  desc: { fontSize: 12.8, color: MUTED, lineHeight: 18, marginVertical: 4 },
  price: { fontSize: 16, fontWeight: '800', color: '#5BFF9E' },
  unit: { fontSize: 12, color: MUTED, fontWeight: '500' },
  meta: { fontSize: 12, color: MUTED, marginTop: 2 },
  calBox: { backgroundColor: CARD, borderWidth: 1, borderColor: BORDER, borderRadius: 16, padding: 16, marginTop: 10 },
  row: { flexDirection: 'row' },
  cellH: { padding: 8, textAlign: 'center', borderWidth: 1, borderColor: BORDER, backgroundColor: '#0a1610', fontWeight: '700', fontSize: 12 },
  cell: { paddingVertical: 8, paddingHorizontal: 6, textAlign: 'center', borderWidth: 1, borderColor: BORDER, fontSize: 13 },
  leg: { fontSize: 12 },
});
