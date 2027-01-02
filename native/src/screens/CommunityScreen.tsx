import React, { useEffect, useState } from 'react';
import { Alert, Pressable, RefreshControl, ScrollView, StyleSheet, View } from 'react-native';
import { useAuth } from '../auth';
import { BG, BORDER, CARD, GREEN, INK, MUTED } from '../config';
import { Text, TextInput } from '../ui';
import { Post, SAMPLE_POSTS, createPost, getPosts } from '../api_content';

const AMBER = '#FFA726';
const TABS: [string, string][] = [['tips', 'Farming Tips'], ['prices', 'Price Reports'], ['animals', 'Animal Talk'], ['help', 'Ask for Help']];
const initials = (n?: string) => (n || 'U').split(' ').map((w) => w[0]).join('').toUpperCase().slice(0, 2);

function Item({ ini, color, author, ago, text, likes0 }: { ini: string; color: string; author: string; ago: string; text: string; likes0: number }) {
  const [likes, setLikes] = useState(likes0);
  return (
    <View style={s.post}>
      <View style={[s.av, { backgroundColor: color }]}><Text style={{ color: '#000', fontWeight: '800' }}>{ini}</Text></View>
      <View style={{ flex: 1 }}>
        <Text style={{ fontSize: 13, fontWeight: '700', marginBottom: 4 }}>{author} <Text style={{ color: MUTED, fontWeight: '400', fontSize: 12 }}>  {ago}</Text></Text>
        <Text style={{ color: MUTED, fontSize: 14, lineHeight: 21, marginBottom: 8 }}>{text}</Text>
        <Pressable style={s.like} onPress={() => setLikes(likes + 1)}><Text style={{ color: MUTED, fontSize: 12.5 }}>👍 {likes}</Text></Pressable>
      </View>
    </View>
  );
}

const ago = (d?: string) => {
  if (!d) return 'Just now';
  const m = Math.max(0, Math.round((Date.now() - new Date(d).getTime()) / 60000));
  return m < 1 ? 'Just now' : m < 60 ? m + 'm ago' : m < 1440 ? Math.round(m / 60) + 'h ago' : Math.round(m / 1440) + 'd ago';
};

export default function CommunityScreen({ navigation }: any) {
  const { session } = useAuth();
  const [tab, setTab] = useState('tips');
  const [posts, setPosts] = useState<Post[]>([]);
  const [text, setText] = useState('');
  const [busy, setBusy] = useState(false);
  const [refreshing, setRefreshing] = useState(false);
  const load = async () => { setPosts(await getPosts()); setRefreshing(false); };
  useEffect(() => { load(); }, []);

  const submit = async () => {
    const t = text.trim();
    if (!t) return Alert.alert('Write something first');
    if (!session) return Alert.alert('Please log in to post', '', [{ text: 'Cancel' }, { text: 'Log in', onPress: () => navigation?.navigate?.('Login') }]);
    const meta: any = session.user?.user_metadata || {};
    const name = meta.full_name || meta.name || (session.user?.email || 'You').split('@')[0];
    setBusy(true);
    try { await createPost(name, t); setText(''); Alert.alert('✅ Post shared with the community!'); load(); }
    catch (e: any) { Alert.alert('Could not post', e.message); }
    setBusy(false);
  };

  return (
    <ScrollView style={{ flex: 1, backgroundColor: BG }} contentContainerStyle={{ padding: 16, paddingBottom: 40 }} keyboardShouldPersistTaps="handled"
      refreshControl={<RefreshControl refreshing={refreshing} tintColor={GREEN} onRefresh={() => { setRefreshing(true); load(); }} />}>
      <Text style={s.h2}>🌱 Community</Text>
      <Text style={s.sub}>Connect with farmers, buyers & agri experts across Uganda</Text>
      <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: 10, marginVertical: 16 }}>
        {TABS.map(([k, l]) => (
          <Pressable key={k} style={[s.tab, tab === k && s.tabOn]} onPress={() => setTab(k)}><Text style={[{ fontWeight: '600', fontSize: 13 }, tab === k && { color: INK }]}>{l}</Text></Pressable>
        ))}
      </View>
      {posts.map((p) => (
        <Item key={p.id} ini={initials(p.author_name)} color={GREEN} author={p.author_name || 'Farmer'} ago={ago(p.created_at)} text={p.content} likes0={0} />
      ))}
      {SAMPLE_POSTS.map((p) => (
        <Item key={p.id} ini={p.initials} color={p.color === 'amber' ? AMBER : GREEN} author={p.author} ago={p.ago} text={p.content} likes0={p.likes} />
      ))}
      <View style={s.compose}>
        <TextInput style={s.input} multiline value={text} onChangeText={setText} placeholder="Share a farming tip, price update, animal advice, or question…" />
        <View style={{ flexDirection: 'row', gap: 8, justifyContent: 'flex-end', marginTop: 10 }}>
          <Pressable style={s.clear} onPress={() => setText('')}><Text style={{ color: GREEN, fontWeight: '600' }}>Clear</Text></Pressable>
          <Pressable style={[s.post2, busy && { opacity: 0.5 }]} disabled={busy} onPress={submit}><Text style={{ color: INK, fontWeight: '700' }}>{busy ? 'Posting…' : 'Post to Community'}</Text></Pressable>
        </View>
      </View>
    </ScrollView>
  );
}

const s = StyleSheet.create({
  h2: { fontSize: 30, fontWeight: '800', backgroundColor: '#07170e', marginHorizontal: -16, paddingHorizontal: 16, paddingTop: 24 }, sub: { color: MUTED, fontSize: 17, lineHeight: 24, backgroundColor: '#07170e', marginHorizontal: -16, paddingHorizontal: 16, paddingTop: 6, paddingBottom: 18, borderBottomWidth: 1, borderBottomColor: BORDER, marginBottom: 18 },
  tab: { paddingHorizontal: 14, paddingVertical: 8, borderRadius: 20, borderWidth: 1, borderColor: GREEN },
  tabOn: { backgroundColor: GREEN },
  post: { flexDirection: 'row', gap: 12, paddingVertical: 14, borderBottomWidth: 1, borderBottomColor: BORDER },
  av: { width: 38, height: 38, borderRadius: 19, alignItems: 'center', justifyContent: 'center' },
  like: { alignSelf: 'flex-start', backgroundColor: CARD, borderWidth: 1, borderColor: BORDER, borderRadius: 20, paddingHorizontal: 10, paddingVertical: 3 },
  compose: { backgroundColor: CARD, borderWidth: 1, borderColor: BORDER, borderRadius: 14, padding: 16, marginTop: 20 },
  input: { backgroundColor: BG, borderWidth: 1, borderColor: BORDER, borderRadius: 10, padding: 12, minHeight: 80, textAlignVertical: 'top' },
  clear: { borderWidth: 1, borderColor: GREEN, borderRadius: 12, paddingHorizontal: 18, paddingVertical: 10 },
  post2: { backgroundColor: GREEN, borderRadius: 12, paddingHorizontal: 20, paddingVertical: 10 },
});
