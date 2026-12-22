import React from 'react';
import { Alert, Linking, StyleSheet, Text, View } from 'react-native';
import { useAuth } from '../auth';
import { Button } from '../ui';
import { WEBSITE } from '../config';

export default function AccountScreen() {
  const { session, signOut } = useAuth();
  return (
    <View style={s.c}>
      <Text style={s.email}>{session?.user.email}</Text>
      <Button title="Privacy policy" kind="ghost" onPress={() => Linking.openURL(WEBSITE + '/legal/privacy-policy.html')} />
      <View style={{ height: 10 }} />
      <Button title="Delete my account" kind="ghost" onPress={() => Linking.openURL(WEBSITE + '/delete-account')} />
      <View style={{ height: 10 }} />
      <Button title="Sign out" onPress={() => Alert.alert('Sign out?', '', [{ text: 'Cancel' }, { text: 'Sign out', onPress: signOut }])} />
    </View>
  );
}
const s = StyleSheet.create({
  c: { flex: 1, padding: 20, backgroundColor: '#F4FAF5' },
  email: { fontSize: 18, fontWeight: '700', marginBottom: 24 },
});
