import React from 'react';
import { Animated, Easing, Image, Pressable, StyleSheet, View } from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';
import { useFocusEffect } from '@react-navigation/native';
import { getLiveBoard, notifications } from './api';
import { useAuth } from './auth';
import { useCart } from './cart';
import { BORDER, CARD, GREEN, INK, MUTED } from './config';
import { Text, HEAD } from './ui';

const LOGO = require('../assets/logo.png');
export const firstName = (s: any) => String(s?.user?.user_metadata?.full_name || s?.user?.email || '').split(/[ @]/)[0];

// Top bar of the installed website app: logo + bell on the left, photo and name pill on the right.
export function AppHeader({ navigation, back }: any) {
  const { session } = useAuth();
  const insets = useSafeAreaInsets();
  const [unread, setUnread] = React.useState(0);
  useFocusEffect(React.useCallback(() => {
    if (session) notifications().then((r) => setUnread(r.unread || 0)).catch(() => {});
  }, [session]));
  const avatar = (session?.user?.user_metadata as any)?.avatar_url;
  const name = firstName(session);
  return (
    <View style={[s.header, { paddingTop: insets.top + 6 }]}>
      {back ? <Pressable onPress={() => navigation.goBack()} style={s.back}><Text style={{ fontSize: 26, color: '#EAF4EC', marginTop: -3 }}>‹</Text></Pressable> : null}
      <Pressable onPress={() => navigation.navigate('Tabs', { screen: 'Home' })}><Image source={LOGO} style={s.logo} resizeMode="contain" /></Pressable>
      <Pressable style={s.bell} onPress={() => navigation.navigate('Alerts')}>
        <Text style={{ fontSize: 22 }}>🔔</Text>
        {unread > 0 && <View style={s.badge}><Text style={s.badgeT}>{unread > 99 ? '99+' : unread}</Text></View>}
      </Pressable>
      <View style={{ flex: 1 }} />
      {session ? (
        <Pressable style={s.me} onPress={() => navigation.navigate('More')}>
          {avatar ? <Image source={{ uri: avatar }} style={s.av} /> : <View style={[s.av, { backgroundColor: '#17e06b', borderWidth: 0, alignItems: 'center', justifyContent: 'center' }]}><Text style={{ color: INK, fontWeight: '800', fontSize: 20 }}>{(name || '?').charAt(0).toUpperCase()}</Text></View>}
          <View style={s.pill}><Text style={s.pillT} numberOfLines={1}>{name || 'Me'}</Text></View>
        </Pressable>
      ) : (
        <Pressable style={s.pill} onPress={() => navigation.navigate('Login')}><Text style={s.pillT}>Log in</Text></Pressable>
      )}
    </View>
  );
}

// Scrolling live-price strip under the header.
export function Ticker() {
  const [rows, setRows] = React.useState<{ crop: string; avg: number | null; change_pct: number | null }[]>([]);
  const x = React.useRef(new Animated.Value(0)).current;
  const [w, setW] = React.useState(0);
  React.useEffect(() => { getLiveBoard().then((r) => setRows((r.rows || []).filter((q) => q.avg))).catch(() => {}); }, []);
  React.useEffect(() => {
    if (!w) return;
    x.setValue(0);
    const a = Animated.loop(Animated.timing(x, { toValue: -w, duration: Math.max(20000, w * 28), easing: Easing.linear, useNativeDriver: true }));
    a.start();
    return () => a.stop();
  }, [w, x]);
  if (!rows.length) return <View style={s.tick} />;
  const row = rows.map((r) => {
    const up = (r.change_pct || 0) >= 0;
    return (
      <Text key={r.crop} style={s.tickT}>
        {r.crop} <Text style={{ color: up ? GREEN : '#ff6b4a', fontWeight: '700' }}>UGX {Math.round(r.avg || 0).toLocaleString('en-US')}/kg{r.change_pct ? (up ? ' ↑' : ' ↓') : ''}</Text>{'        '}
      </Text>
    );
  });
  return (
    <View style={s.tick}>
      <Animated.View style={{ flexDirection: 'row', transform: [{ translateX: x }] }}>
        <View onLayout={(e) => setW(e.nativeEvent.layout.width)} style={{ flexDirection: 'row' }}>{row}</View>
        <View style={{ flexDirection: 'row' }}>{row}</View>
      </Animated.View>
    </View>
  );
}

// Floating cart (left edge) and chat (right) buttons shown on every screen.
export function Floating({ navigate, bottom }: { navigate: (n: string) => void; bottom: number }) {
  const { lines } = useCart();
  const count = lines.reduce((a, l) => a + l.qty, 0);
  return (
    <View pointerEvents="box-none" style={StyleSheet.absoluteFill}>
      <Pressable style={[s.cart, { bottom }]} onPress={() => navigate('Cart')}>
        <Text style={{ fontSize: 22, marginLeft: -10 }}>🛒</Text>
        {count > 0 && <View style={s.cartBadge}><Text style={s.badgeT}>{count}</Text></View>}
      </Pressable>
      <Pressable style={[s.chat, { bottom }]} onPress={() => navigate('Contact')}>
        <Text style={{ fontSize: 26 }}>💬</Text>
      </Pressable>
    </View>
  );
}

const s = StyleSheet.create({
  header: { flexDirection: 'row', alignItems: 'center', paddingHorizontal: 12, paddingBottom: 8, backgroundColor: '#050B08', borderBottomWidth: 1, borderBottomColor: BORDER + '99' },
  logo: { width: 48, height: 48 },
  back: { width: 40, height: 40, borderRadius: 12, borderWidth: 1, borderColor: BORDER, backgroundColor: '#0c150f', alignItems: 'center', justifyContent: 'center', marginRight: 8 },
  bell: { marginLeft: 6, padding: 6 },
  badge: { position: 'absolute', top: 0, right: 0, minWidth: 18, height: 18, borderRadius: 9, backgroundColor: GREEN, alignItems: 'center', justifyContent: 'center', paddingHorizontal: 3 },
  badgeT: { color: INK, fontSize: 10, fontWeight: '800' },
  me: { flexDirection: 'row', alignItems: 'center', gap: 8 },
  av: { width: 40, height: 40, borderRadius: 20, borderWidth: 1, borderColor: BORDER },
  pill: { borderWidth: 1.5, borderColor: GREEN, borderRadius: 12, paddingHorizontal: 12, paddingVertical: 9, maxWidth: 150 },
  pillT: { color: GREEN, fontWeight: '700', fontSize: 15 },
  tick: { height: 40, overflow: 'hidden', justifyContent: 'center', borderBottomWidth: 1, borderBottomColor: BORDER + '99', backgroundColor: '#050B08' },
  tickT: { fontSize: 15, color: '#EAF4EC', fontWeight: '500' },
  cart: { position: 'absolute', left: -18, width: 56, height: 56, borderRadius: 28, backgroundColor: '#12d868', alignItems: 'flex-end', justifyContent: 'center', paddingRight: 10, shadowColor: GREEN, shadowOpacity: 0.6, shadowRadius: 10, elevation: 8 },
  cartBadge: { position: 'absolute', top: -2, right: 4, minWidth: 18, height: 18, borderRadius: 9, backgroundColor: '#f44336', alignItems: 'center', justifyContent: 'center' },
  chat: { position: 'absolute', right: 14, width: 58, height: 58, borderRadius: 29, backgroundColor: '#17d96a', alignItems: 'center', justifyContent: 'center', shadowColor: GREEN, shadowOpacity: 0.6, shadowRadius: 10, elevation: 8 },
});
