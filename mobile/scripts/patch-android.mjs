// Run after `cap add android`. Applies the Play Store settings that the generated
// project does not have by default, so the build is repeatable from a clean checkout:
//   - location permissions (checkout "use my location" button)
//   - no cleartext traffic, no cloud-backup of app data
//   - versionCode / versionName from ANDROID_VERSION_CODE / ANDROID_VERSION_NAME
//   - release signing from KEYSTORE_PATH / KEYSTORE_PASSWORD / KEY_ALIAS / KEY_PASSWORD
// Safe to run more than once. Never writes secrets to disk.
import { readFileSync, writeFileSync, existsSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import { dirname, resolve } from 'node:path';

const root = resolve(dirname(fileURLToPath(import.meta.url)), '..', 'android');
if (!existsSync(root)) {
  console.error('✗ android/ not found. Run `npx cap add android` first.');
  process.exit(1);
}

// ── AndroidManifest.xml ──────────────────────────────────────────────────────
const manifestPath = resolve(root, 'app/src/main/AndroidManifest.xml');
let manifest = readFileSync(manifestPath, 'utf8');
const perms = ['ACCESS_COARSE_LOCATION', 'ACCESS_FINE_LOCATION', 'ACCESS_NETWORK_STATE'];
for (const p of perms) {
  const line = `<uses-permission android:name="android.permission.${p}" />`;
  if (!manifest.includes(`android.permission.${p}"`)) {
    manifest = manifest.replace(/(\s*)<\/manifest>/, `\n    ${line}$1</manifest>`);
  }
}
if (!manifest.includes('android:scheme="com.agribridge.app"')) {
  // Deep link used to return from the system browser after Google sign-in.
  manifest = manifest.replace(/(<activity[\s\S]*?<\/intent-filter>)/, `$1
            <intent-filter>
                <action android:name="android.intent.action.VIEW" />
                <category android:name="android.intent.category.DEFAULT" />
                <category android:name="android.intent.category.BROWSABLE" />
                <data android:scheme="com.agribridge.app" android:host="auth" />
            </intent-filter>`);
}
manifest = manifest
  .replace(/android:allowBackup="true"/, 'android:allowBackup="false"')
  .replace(/<application(?![^>]*usesCleartextTraffic)/, '<application\n        android:usesCleartextTraffic="false"');
writeFileSync(manifestPath, manifest);

// ── app/build.gradle ─────────────────────────────────────────────────────────
const gradlePath = resolve(root, 'app/build.gradle');
let gradle = readFileSync(gradlePath, 'utf8');

const code = parseInt(process.env.ANDROID_VERSION_CODE || '1', 10);
if (!Number.isInteger(code) || code < 1) {
  console.error('✗ ANDROID_VERSION_CODE must be a whole number, 1 or more.');
  process.exit(1);
}
const name = process.env.ANDROID_VERSION_NAME || '1.0.0';
gradle = gradle
  .replace(/versionCode\s+\d+/, `versionCode ${code}`)
  .replace(/versionName\s+"[^"]*"/, `versionName "${name.replace(/"/g, '')}"`);

if (!gradle.includes('signingConfigs')) {
  const signing = `    signingConfigs {
        release {
            def ks = System.getenv('KEYSTORE_PATH')
            if (ks) {
                storeFile file(ks)
                storePassword System.getenv('KEYSTORE_PASSWORD')
                keyAlias System.getenv('KEY_ALIAS')
                keyPassword System.getenv('KEY_PASSWORD')
            }
        }
    }
    buildTypes {`;
  gradle = gradle.replace('    buildTypes {', signing);
  gradle = gradle.replace(
    /release \{\s*\n\s*minifyEnabled false/,
    "release {\n            if (System.getenv('KEYSTORE_PATH')) { signingConfig signingConfigs.release }\n            minifyEnabled false"
  );
}
writeFileSync(gradlePath, gradle);
console.log(`✓ Android project patched (versionCode ${code}, versionName ${name}).`);
