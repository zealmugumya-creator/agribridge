import * as ImagePicker from 'expo-image-picker';

export async function pickPhoto(camera = false): Promise<string | null> {
  const perm = camera ? await ImagePicker.requestCameraPermissionsAsync() : await ImagePicker.requestMediaLibraryPermissionsAsync();
  if (!perm.granted) throw new Error('Permission denied. Allow access in Settings to add a photo.');
  const res = camera
    ? await ImagePicker.launchCameraAsync({ quality: 0.7, allowsEditing: true })
    : await ImagePicker.launchImageLibraryAsync({ mediaTypes: ['images'], quality: 0.7, allowsEditing: true });
  return res.canceled ? null : res.assets[0].uri;
}
