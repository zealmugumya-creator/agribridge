import React, { useEffect, useMemo, useState } from 'react';
import { ActivityIndicator, Alert, FlatList, Image, Linking, Pressable, RefreshControl, ScrollView, StyleSheet, View } from 'react-native';
import { BG, BORDER, CARD, GREEN, INK, MUTED } from '../config';
import { Text } from '../ui';
import { Course, getTraining } from '../api_content';

const FILTERS: [string, string][] = [['all', 'All'], ['beginner', 'Beginner'], ['intermediate', 'Intermediate'], ['advanced', 'Advanced']];
const LV: Record<string, string> = { beginner: '#17E06B', intermediate: '#FFA726', advanced: '#ff6b6b' };
const ytId = (u: string) => { const m = (u || '').match(/(?:embed\/|watch\?v=|youtu\.be\/)([^&?/]+)/); return m ? m[1] : null; };

export default function LearnScreen(_: any) {
  const [items, setItems] = useState<Course[]>([]);
  const [f, setF] = useState('all');
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const load = async () => { setItems(await getTraining()); setLoading(false); setRefreshing(false); };
  useEffect(() => { load(); }, []);
  const shown = useMemo(() => (f === 'all' ? items : items.filter((t) => t.level === f)), [items, f]);

  const play = (t: Course) => {
    if (!t.video_url) return Alert.alert('Video not available');
    Linking.openURL(t.video_url).catch(() => Alert.alert('Video not available'));
  };

  const header = (
    <View>
      <View style={{ padding: 16 }}>
        <Text style={s.h2}>🎓 Farmer Training</Text>
        <Text style={s.sub}>Expert video guides to boost your yields and income — crops AND livestock</Text>
      </View>
      <ScrollView horizontal showsHorizontalScrollIndicator={false} contentContainerStyle={{ paddingHorizontal: 16, gap: 8, paddingBottom: 12 }}>
        {FILTERS.map(([k, l]) => (
          <Pressable key={k} style={[s.chip, f === k && s.chipOn]} onPress={() => setF(k)}><Text style={[s.chipT, f === k && { color: INK }]}>{l}</Text></Pressable>
        ))}
      </ScrollView>
    </View>
  );

  return (
    <FlatList
      style={{ flex: 1, backgroundColor: BG }}
      data={shown}
      keyExtractor={(t) => String(t.id)}
      ListHeaderComponent={header}
      refreshControl={<RefreshControl refreshing={refreshing} tintColor={GREEN} onRefresh={() => { setRefreshing(true); load(); }} />}
      contentContainerStyle={{ paddingBottom: 40 }}
      ListEmptyComponent={loading ? <ActivityIndicator color={GREEN} style={{ marginTop: 40 }} /> : <View style={{ alignItems: 'center', padding: 40 }}><Text style={{ fontSize: 36 }}>🎓</Text><Text style={{ color: MUTED, marginTop: 8 }}>No modules for this level.</Text></View>}
      renderItem={({ item: t }) => {
        const id = ytId(t.video_url);
        const lvl = t.level || 'beginner';
        return (
          <View style={s.card}>
            <Pressable onPress={() => play(t)} style={s.thumb}>
              {id ? <Image source={{ uri: `https://img.youtube.com/vi/${id}/hqdefault.jpg` }} style={StyleSheet.absoluteFill} /> : <Text style={{ fontSize: 40 }}>📦</Text>}
              <View style={s.play}><Text style={{ color: INK, fontSize: 18 }}>▶</Text></View>
              <View style={[s.lvl, { backgroundColor: LV[lvl] || GREEN }]}><Text style={{ color: INK, fontSize: 11, fontWeight: '800' }}>{lvl}</Text></View>
            </Pressable>
            <View style={{ padding: 14 }}>
              <Text style={{ fontSize: 16, fontWeight: '700' }}>{t.title || 'Training Module'}</Text>
              <Text style={{ color: MUTED, fontSize: 13, marginTop: 4, lineHeight: 19 }}>{t.description || ''}</Text>
              <View style={{ flexDirection: 'row', justifyContent: 'space-between', alignItems: 'center', marginTop: 12 }}>
                <Text style={{ color: MUTED, fontSize: 13 }}>⏱ {t.duration_mins || 45} min</Text>
                <Pressable style={s.watch} onPress={() => play(t)}><Text style={{ color: INK, fontWeight: '700' }}>Watch ▶</Text></Pressable>
              </View>
            </View>
          </View>
        );
      }}
    />
  );
}

const s = StyleSheet.create({
  h2: { fontSize: 30, fontWeight: '800', backgroundColor: '#07170e', marginHorizontal: -16, paddingHorizontal: 16, paddingTop: 24 }, sub: { color: MUTED, fontSize: 17, lineHeight: 24, backgroundColor: '#07170e', marginHorizontal: -16, paddingHorizontal: 16, paddingTop: 6, paddingBottom: 18, borderBottomWidth: 1, borderBottomColor: BORDER, marginBottom: 18 },
  chip: { paddingHorizontal: 14, paddingVertical: 8, borderRadius: 20, borderWidth: 1, borderColor: BORDER, backgroundColor: CARD },
  chipOn: { backgroundColor: GREEN, borderColor: GREEN }, chipT: { fontSize: 13, fontWeight: '600' },
  card: { backgroundColor: CARD, borderWidth: 1, borderColor: BORDER, borderRadius: 16, marginHorizontal: 16, marginBottom: 14, overflow: 'hidden' },
  thumb: { height: 160, backgroundColor: '#0a1610', alignItems: 'center', justifyContent: 'center' },
  play: { width: 50, height: 50, borderRadius: 25, backgroundColor: GREEN, alignItems: 'center', justifyContent: 'center', opacity: 0.95 },
  lvl: { position: 'absolute', top: 10, left: 10, borderRadius: 12, paddingHorizontal: 10, paddingVertical: 3 },
  watch: { backgroundColor: GREEN, borderRadius: 10, paddingHorizontal: 16, paddingVertical: 8 },
});
