import React from 'react';
import { View } from 'react-native';
import { Text } from '../ui';
import { Btn, Card, Page, SectionTitle, open, sc } from '../infoKit';

const STATS = [['5M+', 'Farmers addressable'], ['UGX 8T', 'Annual farm GDP'], ['40%', 'Post-harvest loss'], ['16+', 'Animal species'], ['35+', 'Crops listed']];
const PROBLEMS = [
  ['💸', 'Middlemen take 60%+', 'Farm-gate prices are 3× lower than Kampala market prices.'],
  ['📉', 'No price transparency', 'Farmers sell crops and animals without knowing market rates.'],
  ['🗑️', '40% post-harvest waste', 'No cold chain, storage or lined-up buyers means crops rot.'],
  ['📵', 'Digital divide', '70% of farmers only own basic feature phones.'],
];
const SOLUTIONS = [
  ['🌐', 'Crop + Animal Marketplace', 'Farmers list produce and livestock. Buyers order directly.'],
  ['📊', 'Live Price Intelligence', 'Prices from 50+ markets, updated daily.'],
  ['📱', 'USSD *789# for all phones', 'No data needed, works on any basic phone.'],
  ['🩺', 'AI Crop + Animal Doctor', 'Free diagnosis for crop and livestock diseases.'],
  ['💳', 'Mobile Money Payments', 'MTN MoMo and Airtel Money. No bank needed.'],
];
const FAQ = [
  ['How do I register as a farmer?', 'Tap Join Free, fill in your name, phone and district. Or dial *789# from any MTN or Airtel phone.'],
  ['Can I sell both crops and animals?', 'Yes. List crops on the Marketplace and livestock, poultry, fish or honey on the Animals page. Listing is free.'],
  ['Is AgriBridge free for farmers?', 'Listing is always free. A small commission applies only when a sale completes.'],
  ['How does payment work?', 'Buyers pay via MTN Mobile Money or Airtel Money. Funds are held until delivery is confirmed, then released to the farmer.'],
  ['How do I contact support?', 'WhatsApp +256 755 966 690, email agribrige@gmail.com, or *789# then Support.'],
];

export default function AboutScreen({ navigation }: any) {
  const [openQ, setOpenQ] = React.useState<number | null>(null);
  return (
    <Page title="Transforming Uganda's Agriculture" sub="AgriBridge connects smallholder farmers directly to urban buyers, hotels and exporters.">
      <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: 8, marginBottom: 12 }}>
        {STATS.map(([n, l]) => (
          <Card key={l} style={{ width: '31%', padding: 10, marginBottom: 0 }}>
            <Text style={{ fontWeight: '800', fontSize: 16 }}>{n}</Text>
            <Text style={{ fontSize: 11, opacity: 0.7 }}>{l}</Text>
          </Card>
        ))}
      </View>
      <SectionTitle a="The" b="Problem" />
      {PROBLEMS.map(([ic, t, d]) => (<Card key={t}><Text style={sc.title}>{ic} {t}</Text><Text style={sc.desc}>{d}</Text></Card>))}
      <SectionTitle a="Our" b="Solution" />
      {SOLUTIONS.map(([ic, t, d]) => (<Card key={t}><Text style={sc.title}>{ic} {t}</Text><Text style={sc.desc}>{d}</Text></Card>))}
      <SectionTitle a="Frequently asked" b="Questions" />
      {FAQ.map(([q, a], i) => (
        <Card key={q}>
          <Text style={sc.title} onPress={() => setOpenQ(openQ === i ? null : i)}>{openQ === i ? '▲' : '▼'} {q}</Text>
          {openQ === i && <Text style={sc.desc}>{a}</Text>}
        </Card>
      ))}
      <View style={{ gap: 10, marginTop: 8 }}>
        <Btn title="✉️ Contact us" onPress={() => navigation.navigate('Contact')} />
        <Btn title="WhatsApp +256 755 966 690" outline onPress={() => open('https://wa.me/256755966690')} />
      </View>
    </Page>
  );
}
