import React, { useState } from 'react';
import { Alert, Linking, Pressable, ScrollView, StyleSheet, View } from 'react-native';
import { BG, BORDER, CARD, GREEN, INK, MUTED } from '../config';
import { Text, TextInput } from '../ui';
import { ANIMAL_DB, ANIMAL_OPTS, CROP_DB, CROP_OPTS, CROP_PHONE, Diag, bookVet, diagnose, saveReport } from '../api_content';

const AMBER = '#FFA726';

function Select({ label, value, options, onChange, accent }: { label: string; value: string; options: string[]; onChange: (v: string) => void; accent: string }) {
  const [open, setOpen] = useState(false);
  const opts = options.filter((o) => !o.endsWith('…'));
  const ph = options.find((o) => o.endsWith('…')) || 'Select…';
  return (
    <View style={{ marginBottom: 12 }}>
      <Text style={s.label}>{label}</Text>
      <Pressable style={s.sel} onPress={() => setOpen(!open)}>
        <Text style={{ color: value ? undefined : MUTED, flex: 1 }}>{value || ph}</Text>
        <Text style={{ color: MUTED }}>{open ? '▲' : '▼'}</Text>
      </Pressable>
      {open && (
        <View style={s.list}>
          {opts.map((o) => (
            <Pressable key={o} style={s.opt} onPress={() => { onChange(o); setOpen(false); }}>
              <Text style={[{ fontSize: 14 }, o === value && { color: accent, fontWeight: '700' }]}>{o}</Text>
            </Pressable>
          ))}
        </View>
      )}
    </View>
  );
}

export default function DoctorScreen({ navigation, route }: any) {
  const [mode, setMode] = useState<'crop' | 'animal'>(route?.params?.mode === 'animal' ? 'animal' : 'crop');
  const animal = mode === 'animal';
  const accent = animal ? AMBER : GREEN;
  const [f, setF] = useState<Record<string, string>>({ duration: CROP_OPTS.duration[0], weather: CROP_OPTS.weather[0], count: ANIMAL_OPTS.count[0] });
  const set = (k: string) => (v: string) => setF((p) => ({ ...p, [k]: v }));
  const [res, setRes] = useState<{ d: Diag; sub: string } | null>(null);

  const switchMode = (m: 'crop' | 'animal') => { setMode(m); setRes(null); };

  const run = () => {
    if (animal) {
      if (!f.animal || !f.aSymptom) return Alert.alert('Please select animal type and symptom');
      const d = diagnose(ANIMAL_DB, f.animal, f.aSymptom, 'Fever / High temperature');
      setRes({ d, sub: `${d.conf} · Animal: ${f.animal}${f.aDistrict ? ' · ' + f.aDistrict + ' District' : ''} · ${f.count}` });
    } else {
      if (!f.crop || !f.symptom) return Alert.alert('Please select at least the crop and symptom');
      const d = diagnose(CROP_DB, f.crop, f.symptom, 'Yellowing / Chlorosis');
      setRes({ d, sub: `${d.conf} · Crop: ${f.crop}${f.district ? ' · ' + f.district + ' District' : ''} · ${f.weather}` });
    }
  };

  const report = async () => {
    if (!res) return;
    try {
      if (animal) await saveReport('animal', { name: f.animal, symptom: f.aSymptom, diagnosis: res.d.name, district: f.aDistrict, notes: f.aDesc });
      else await saveReport('crop', { name: f.crop, part: f.part, symptom: f.symptom, diagnosis: res.d.name, district: f.district, weather: f.weather, notes: f.desc });
      Alert.alert(animal ? 'Reported to DVO' : 'Report saved! Extension officer will follow up within 48hrs ✅');
    } catch (e: any) { Alert.alert('Could not save report', e.message); }
  };
  const book = async () => {
    try { await bookVet('Emergency Vet Visit'); Alert.alert('✅ Emergency Vet Visit booked! Vet will call within 2 hours ✅'); }
    catch (e: any) { Alert.alert('Could not book', e.message); }
  };

  const co = CROP_OPTS, ao = ANIMAL_OPTS;
  return (
    <ScrollView style={{ flex: 1, backgroundColor: BG }} contentContainerStyle={{ padding: 16, paddingBottom: 40 }} keyboardShouldPersistTaps="handled">
      <Text style={s.h2}>{animal ? '🐄 AI Animal Doctor' : '🩺 AI Crop Doctor'}</Text>
      <Text style={s.sub}>{animal ? 'Describe your animal problem — free diagnosis' : 'Describe your crop problem — get expert advice instantly, free'}</Text>
      <Text style={s.warn}>⚠️ <Text style={{ fontWeight: '700' }}>AI guidance only</Text> — not a substitute for a certified {animal ? 'veterinarian. Confirm with a vet before giving any medicine, and follow the dosage on the product label.' : 'agronomist. Confirm with an expert before applying any chemicals, and follow the label instructions.'}</Text>
      <View style={s.tabs}>
        <Pressable style={[s.tab, !animal && { backgroundColor: GREEN }]} onPress={() => switchMode('crop')}><Text style={[s.tabT, !animal && { color: INK }]}>🩺 Crop Doctor</Text></Pressable>
        <Pressable style={[s.tab, animal && { backgroundColor: AMBER }]} onPress={() => switchMode('animal')}><Text style={[s.tabT, animal && { color: '#1a0f00' }]}>🐄 Animal Doctor</Text></Pressable>
      </View>

      <View style={s.card}>
        <View style={{ flexDirection: 'row', gap: 12, marginBottom: 18 }}>
          <View style={[s.ic, { borderColor: accent }]}><Text style={{ fontSize: 24 }}>🔬</Text></View>
          <View style={{ flex: 1 }}>
            <Text style={{ fontSize: 17, fontWeight: '700' }}>{animal ? 'Diagnose Your Animal' : 'Diagnose Your Crop'}</Text>
            <Text style={{ fontSize: 12.5, color: MUTED }}>{animal ? 'AI trained on Uganda livestock disease data — MAAIF & NaLIRRI approved' : 'AI trained on Ugandan farming conditions — NARO, NAADS & IITA data'}</Text>
          </View>
        </View>
        {animal ? (
          <>
            <Select accent={accent} label="Animal Type" value={f.animal} options={ao.animal} onChange={set('animal')} />
            <Select accent={accent} label="Symptom Observed" value={f.aSymptom} options={ao.symptom} onChange={set('aSymptom')} />
            <Select accent={accent} label="How Many Animals Affected?" value={f.count} options={ao.count} onChange={set('count')} />
            <Select accent={accent} label="Your District" value={f.aDistrict} options={ao.district} onChange={set('aDistrict')} />
            <Text style={s.label}>Additional Description (optional)</Text>
            <TextInput style={[s.input, { minHeight: 70 }]} multiline value={f.aDesc} onChangeText={set('aDesc')} placeholder="e.g. '3 cows have had fever for 2 days. Not eating, red eyes. About 4 acres grazing…'" />
          </>
        ) : (
          <>
            <Select accent={accent} label="Crop Type" value={f.crop} options={co.crop} onChange={set('crop')} />
            <Select accent={accent} label="Part Affected" value={f.part} options={co.part} onChange={set('part')} />
            <Select accent={accent} label="Symptoms Visible" value={f.symptom} options={co.symptom} onChange={set('symptom')} />
            <Select accent={accent} label="Duration" value={f.duration} options={co.duration} onChange={set('duration')} />
            <Select accent={accent} label="Your District" value={f.district} options={co.district} onChange={set('district')} />
            <Select accent={accent} label="Recent Rainfall?" value={f.weather} options={co.weather} onChange={set('weather')} />
            <Text style={s.label}>Additional description (optional)</Text>
            <TextInput style={[s.input, { minHeight: 80 }]} multiline value={f.desc} onChangeText={set('desc')} placeholder="e.g. 'Lower leaves turning yellow and falling off. About 30% of plants affected…'" />
          </>
        )}
        <Pressable style={[s.go, { backgroundColor: accent }]} onPress={run}>
          <Text style={{ color: animal ? '#000' : INK, fontWeight: '700', fontSize: 16 }}>{animal ? '🔍 Diagnose My Animal' : '🔍 Diagnose My Crop'}</Text>
        </Pressable>
      </View>

      {res && (
        <View style={[s.card, { borderColor: accent }]}>
          <View style={{ flexDirection: 'row', gap: 12, marginBottom: 14 }}>
            <Text style={{ fontSize: 30 }}>🩺</Text>
            <View style={{ flex: 1 }}>
              <Text style={{ fontSize: 17, fontWeight: '700' }}>🎤 {res.d.name}</Text>
              <Text style={{ fontSize: 12.5, color: MUTED }}>{res.sub}</Text>
            </View>
          </View>
          <Text style={{ lineHeight: 22, marginBottom: 14 }}>{res.d.desc}</Text>
          <View style={s.box}>
            <Text style={s.boxH}>💊 {animal ? 'Recommended Treatment' : `Treatment (${f.duration})`}</Text>
            {res.d.treatment.map((t, i) => (
              <View key={i} style={{ flexDirection: 'row', gap: 10, marginBottom: 8 }}>
                <Text style={{ color: accent, fontWeight: '700', minWidth: 20 }}>{i + 1}.</Text>
                <Text style={{ flex: 1, fontSize: 14 }}>{t}</Text>
              </View>
            ))}
          </View>
          <View style={s.box}>
            <Text style={s.boxH}>🛡️ Prevention</Text>
            <Text style={{ fontSize: 14, lineHeight: 21 }}>{res.d.prevention}</Text>
          </View>
          <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: 10, marginTop: 4 }}>
            {animal && <Pressable style={[s.act, { backgroundColor: AMBER }]} onPress={book}><Text style={{ color: '#000', fontWeight: '700' }}>🩺 Book Vet Now</Text></Pressable>}
            {!animal && <Pressable style={[s.act, { backgroundColor: GREEN }]} onPress={() => Linking.openURL('tel:' + CROP_PHONE)}><Text style={{ color: INK, fontWeight: '700' }}>📞 Call Expert</Text></Pressable>}
            <Pressable style={[s.act, { borderWidth: 1, borderColor: GREEN }]} onPress={report}><Text style={{ color: GREEN, fontWeight: '700' }}>{animal ? '📢 Report to DVO' : '📢 Report to Extension'}</Text></Pressable>
            <Pressable style={[s.act, { borderWidth: 1, borderColor: BORDER }]} onPress={() => navigation?.navigate?.('Supply')}><Text style={{ color: MUTED, fontWeight: '700' }}>🛍️ Buy Treatments</Text></Pressable>
          </View>
        </View>
      )}

      <Pressable style={s.cross} onPress={() => switchMode(animal ? 'crop' : 'animal')}>
        <Text style={{ fontSize: 24 }}>{animal ? '🌿' : '🐄'}</Text>
        <View style={{ flex: 1 }}>
          <Text style={{ fontWeight: '700', color: AMBER }}>{animal ? 'Also need Crop Diagnosis?' : 'Also need Animal Diagnosis?'}</Text>
          <Text style={{ fontSize: 12.5, color: MUTED }}>{animal ? 'Our AI Crop Doctor handles blights, armyworm, mosaic and more — free!' : 'Our AI Animal Doctor handles ECF, FMD, Newcastle, Mastitis and more — free!'}</Text>
        </View>
        <Text style={{ color: AMBER, fontWeight: '700' }}>{animal ? 'Crop Doctor →' : 'Animal Doctor →'}</Text>
      </Pressable>
    </ScrollView>
  );
}

const s = StyleSheet.create({
  h2: { fontSize: 30, fontWeight: '800', backgroundColor: '#07170e', marginHorizontal: -16, paddingHorizontal: 16, paddingTop: 24 }, sub: { color: MUTED, fontSize: 17, lineHeight: 24, backgroundColor: '#07170e', marginHorizontal: -16, paddingHorizontal: 16, paddingTop: 6, paddingBottom: 18, borderBottomWidth: 1, borderBottomColor: BORDER, marginBottom: 18 },
  warn: { color: MUTED, fontSize: 12, lineHeight: 18, marginTop: 8, marginBottom: 14 },
  tabs: { flexDirection: 'row', gap: 8, marginBottom: 14 },
  tab: { flex: 1, paddingVertical: 10, borderRadius: 12, borderWidth: 1, borderColor: BORDER, backgroundColor: CARD, alignItems: 'center' },
  tabT: { fontWeight: '700', fontSize: 14 },
  card: { backgroundColor: CARD, borderWidth: 1, borderColor: BORDER, borderRadius: 16, padding: 18, marginBottom: 18 },
  ic: { width: 48, height: 48, borderRadius: 12, borderWidth: 1, alignItems: 'center', justifyContent: 'center', backgroundColor: 'rgba(23,224,107,.1)' },
  label: { fontSize: 12.5, color: MUTED, marginBottom: 6, fontWeight: '600' },
  sel: { flexDirection: 'row', alignItems: 'center', backgroundColor: BG, borderWidth: 1, borderColor: BORDER, borderRadius: 10, paddingHorizontal: 12, paddingVertical: 12 },
  list: { backgroundColor: BG, borderWidth: 1, borderColor: BORDER, borderRadius: 10, marginTop: 4, maxHeight: 240, overflow: 'hidden' },
  opt: { paddingHorizontal: 12, paddingVertical: 11, borderBottomWidth: 1, borderBottomColor: BORDER },
  input: { backgroundColor: BG, borderWidth: 1, borderColor: BORDER, borderRadius: 10, padding: 12, textAlignVertical: 'top', marginBottom: 14 },
  go: { borderRadius: 12, paddingVertical: 14, alignItems: 'center' },
  box: { backgroundColor: '#0a1610', borderRadius: 10, padding: 14, marginBottom: 12 },
  boxH: { fontWeight: '700', marginBottom: 10, fontSize: 14 },
  act: { borderRadius: 8, paddingHorizontal: 14, paddingVertical: 9 },
  cross: { flexDirection: 'row', gap: 12, alignItems: 'center', backgroundColor: 'rgba(255,167,38,.1)', borderWidth: 1, borderColor: AMBER, borderRadius: 12, padding: 14 },
});
