import React from 'react';
import { ActivityIndicator, Pressable, StyleSheet, Text as RNText, TextInput as RNTextInput, TextProps, TextInputProps, View } from 'react-native';
import { GREEN, INK, TEXT, MUTED } from './config';

// Light text by default on the dark theme; any style passed in still wins.
// One plain, readable face everywhere: Plus Jakarta Sans (headings use the ExtraBold weight via HEAD).
export const HEAD = 'PlusJakartaSans_800ExtraBold';
const BODY: Record<string, string> = { '300': 'PlusJakartaSans_400Regular', '400': 'PlusJakartaSans_400Regular', normal: 'PlusJakartaSans_400Regular', '500': 'PlusJakartaSans_500Medium', '600': 'PlusJakartaSans_600SemiBold', '700': 'PlusJakartaSans_700Bold', bold: 'PlusJakartaSans_700Bold', '800': 'PlusJakartaSans_800ExtraBold', '900': 'PlusJakartaSans_800ExtraBold' };
function face(style: any) {
  const f: any = StyleSheet.flatten(style) || {};
  if (f.fontFamily) return { ...f, fontWeight: undefined };
  return { ...f, fontFamily: BODY[String(f.fontWeight || '400')] || BODY['400'], fontWeight: undefined };
}
export const Text = (p: TextProps) => <RNText {...p} style={[{ color: TEXT }, face(p.style)]} />;
export const TextInput = (p: TextInputProps) => <RNTextInput placeholderTextColor={MUTED} {...p} style={[{ color: TEXT }, face([{ fontFamily: BODY['400'] }, p.style])]} />;

export const ugx = (n: number) => 'UGX ' + Math.round(n || 0).toLocaleString('en-US');

export function Button({ title, onPress, busy, kind = 'primary', disabled }: {
  title: string; onPress: () => void; busy?: boolean; kind?: 'primary' | 'ghost'; disabled?: boolean;
}) {
  const ghost = kind === 'ghost';
  return (
    <Pressable
      accessibilityRole="button"
      onPress={onPress}
      disabled={busy || disabled}
      style={({ pressed }) => [s.btn, ghost && s.ghost, (busy || disabled) && { opacity: 0.5 }, pressed && { opacity: 0.8 }]}
    >
      {busy ? <ActivityIndicator color={ghost ? GREEN : INK} /> : <Text style={[s.btnText, ghost && { color: GREEN }]}>{title}</Text>}
    </Pressable>
  );
}

export const Center = ({ children }: { children: React.ReactNode }) => <View style={s.center}>{children}</View>;

const s = StyleSheet.create({
  btn: { backgroundColor: GREEN, borderRadius: 14, paddingVertical: 14, alignItems: 'center', justifyContent: 'center', minHeight: 48 },
  ghost: { backgroundColor: 'transparent', borderWidth: 1.5, borderColor: GREEN },
  btnText: { color: INK, fontSize: 16, fontWeight: '700' },
  center: { flex: 1, alignItems: 'center', justifyContent: 'center', padding: 24 },
});
