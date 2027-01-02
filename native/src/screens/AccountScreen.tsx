import React from 'react';
import { Alert, Linking, StyleSheet, View } from 'react-native';
import { Text } from '../ui';
import { LANGS, useI18n } from '../i18n';
import { useAuth } from '../auth';
import { Button } from '../ui';
import { WEBSITE } from '../config';

export default function AccountScreen({ navigation }: any) {
  const { lang, setLang, t } = useI18n();
  const { session, signOut } = useAuth();
  return (
    <View style={s.c}>
      <Text style={s.email}>{session?.user.email}</Text>
      <Text style={{ fontWeight: '700', marginBottom: 6 }}>{t('language')}</Text>
      <View style={{ flexDirection: 'row', gap: 8, marginBottom: 18 }}>
        {LANGS.map(([k, l]) => (<View key={k} style={{ flex: 1 }}><Button title={l} kind={lang === k ? 'primary' : 'ghost'} onPress={() => setLang(k)} /></View>))}
      </View>
      <Button title={t('notifications')} kind="ghost" onPress={() => navigation.navigate('Alerts')} />
      <View style={{ height: 10 }} />
      <Button title={t('track')} kind="ghost" onPress={() => navigation.navigate('Track')} />
      <View style={{ height: 10 }} />
      <Button title={t('privacy')} kind="ghost" onPress={() => Linking.openURL(WEBSITE + '/legal/privacy-policy.html')} />
      <View style={{ height: 10 }} />
      <Button title={t('deleteAcc')} kind="ghost" onPress={() => Linking.openURL(WEBSITE + '/delete-account')} />
      <View style={{ height: 10 }} />
      <Button title={t('signOut')} onPress={() => Alert.alert('Sign out?', '', [{ text: 'Cancel' }, { text: 'Sign out', onPress: signOut }])} />
    </View>
  );
}
const s = StyleSheet.create({
  c: { flex: 1, padding: 20, backgroundColor: '#050B08' },
  email: { fontSize: 18, fontWeight: '700', marginBottom: 24 },
});
