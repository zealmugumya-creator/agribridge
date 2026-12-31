import React from 'react';
import { Pressable, ScrollView, StyleSheet, View } from 'react-native';
import { BORDER, CARD, GREEN, INK, MUTED } from './config';
import { HEAD, Text } from './ui';

export const PAID = ['paid', 'completed', 'settled'];
export const FAILED = ['failed', 'cancelled', 'rejected'];
export const DISPUTED = ['disputed', 'on_hold', 'held'];
export const bucket = (p: any) => { const s = String(p.status || 'pending').toLowerCase(); return PAID.includes(s) ? 'paid' : FAILED.includes(s) ? 'failed' : DISPUTED.includes(s) ? 'disputed' : 'pending'; };
export const net = (P: any[], b: string) => P.filter((p) => bucket(p) === b).reduce((a, p) => a + Number(p.net_amount || 0), 0);
export const count = (P: any[], b: string) => P.filter((p) => bucket(p) === b).length;
export const ugx0 = (n: number) => 'UGX ' + Math.round(n || 0).toLocaleString('en-US');

export function Title({ children, right }: { children: React.ReactNode; right?: React.ReactNode }) {
  return <View style={s.titleRow}><Text style={s.title}>{children}</Text>{right}</View>;
}
export function SecHead({ title, link, onLink }: { title: string; link?: string; onLink?: () => void }) {
  return <View style={s.sec}><Text style={s.secT}>{title}</Text>{link ? <Text style={s.link} onPress={onLink}>{link} ›</Text> : null}</View>;
}
export function Stat({ label, value, sub, onPress }: { label: string; value: string; sub: string; onPress?: () => void }) {
  return (
    <Pressable style={s.stat} onPress={onPress} disabled={!onPress}>
      <Text style={s.statL}>{label}</Text>
      <Text style={s.statV} numberOfLines={1} adjustsFontSizeToFit>{value}</Text>
      <Text style={s.statS}>{sub}</Text>
    </Pressable>
  );
}
export const Stats = ({ children }: { children: React.ReactNode }) => <View style={s.stats}>{children}</View>;
export function Empty({ ic, title, body, cta, onCta }: { ic: string; title: string; body: string; cta?: string; onCta?: () => void }) {
  return (
    <View style={s.empty}>
      <Text style={{ fontSize: 38, marginBottom: 6 }}>{ic}</Text>
      <Text style={s.emptyT}>{title}</Text>
      <Text style={s.emptyB}>{body}</Text>
      {cta ? <Pressable style={s.cta} onPress={onCta}><Text style={s.ctaT}>{cta}</Text></Pressable> : null}
    </View>
  );
}
export const Note = ({ children }: { children: React.ReactNode }) => <View style={s.note}><Text style={s.noteT}>{children}</Text></View>;
export function Chips({ items, value, onChange }: { items: { k: string; label: string }[]; value: string; onChange: (k: string) => void }) {
  return (
    <ScrollView horizontal showsHorizontalScrollIndicator={false} contentContainerStyle={{ gap: 10, paddingVertical: 4, paddingRight: 16 }} style={{ marginBottom: 14 }}>
      {items.map((i) => (
        <Pressable key={i.k} style={[s.chip, value === i.k && s.chipOn]} onPress={() => onChange(i.k)}>
          <Text style={[s.chipT, value === i.k && { color: INK }]}>{i.label}</Text>
        </Pressable>
      ))}
    </ScrollView>
  );
}
export const Card = ({ children, style }: { children: React.ReactNode; style?: any }) => <View style={[s.card, style]}>{children}</View>;
export const RefreshLink = ({ onPress }: { onPress: () => void }) => <Text style={s.refresh} onPress={onPress}>↻  Refresh from the server</Text>;

export const s = StyleSheet.create({
  titleRow: { flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', marginBottom: 16, marginTop: 6 },
  title: { fontFamily: HEAD, fontSize: 24, color: '#fff' },
  sec: { flexDirection: 'row', alignItems: 'baseline', justifyContent: 'space-between', marginTop: 26, marginBottom: 12 },
  secT: { fontFamily: HEAD, fontSize: 19, color: '#fff' },
  link: { color: GREEN, fontWeight: '700', fontSize: 15 },
  stats: { flexDirection: 'row', flexWrap: 'wrap', gap: 12, marginBottom: 6 },
  stat: { width: '47.5%', backgroundColor: '#0c150f', borderWidth: 1, borderColor: BORDER, borderRadius: 20, padding: 16 },
  statL: { fontSize: 12, color: MUTED, fontWeight: '700', letterSpacing: 0.8, textTransform: 'uppercase' },
  statV: { fontSize: 30, fontWeight: '800', color: '#fff', marginTop: 6 },
  statS: { fontSize: 13.5, color: MUTED, marginTop: 4 },
  empty: { borderWidth: 1, borderStyle: 'dashed', borderColor: BORDER, borderRadius: 22, padding: 22, alignItems: 'center', backgroundColor: '#0a120d' },
  emptyT: { fontSize: 19, fontWeight: '800', color: '#fff', textAlign: 'center' },
  emptyB: { fontSize: 14.5, color: MUTED, textAlign: 'center', marginTop: 6, lineHeight: 21 },
  cta: { marginTop: 16, backgroundColor: '#25e87b', borderRadius: 14, paddingHorizontal: 28, paddingVertical: 14, shadowColor: GREEN, shadowOpacity: 0.5, shadowRadius: 12, elevation: 6 },
  ctaT: { color: INK, fontWeight: '800', fontSize: 17 },
  note: { borderWidth: 1, borderColor: BORDER, borderRadius: 18, padding: 16, backgroundColor: '#0c150f', marginTop: 14 },
  noteT: { color: MUTED, fontSize: 14.5, lineHeight: 22 },
  chip: { borderWidth: 1, borderColor: BORDER, borderRadius: 26, paddingHorizontal: 20, paddingVertical: 14, backgroundColor: '#0c150f' },
  chipOn: { backgroundColor: '#17e06b', borderColor: '#17e06b' },
  chipT: { fontSize: 16, fontWeight: '700', color: '#EAF4EC' },
  card: { borderWidth: 1, borderColor: BORDER, borderRadius: 20, padding: 16, backgroundColor: '#0c150f', marginBottom: 12 },
  refresh: { color: GREEN, fontWeight: '700', fontSize: 16, marginTop: 22 },
});
