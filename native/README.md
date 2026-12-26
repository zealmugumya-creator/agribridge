# AgriBridge native app (React Native + Expo)

Talks to the same backend and Supabase project as the website.

**Included**
- Sign in (email, Google) and sign-up with the legal-consent step.
- Browse/search produce, cart, checkout with MTN or Airtel push-to-PIN, card (secure page), bank transfer, cash on delivery, payment wait screen.
- My orders with **Track** and **Receipt**, a tracking page (code or order ref), notifications list, privacy and account-deletion links.
- **Photos** for listings and supplier products (camera or gallery).
- **Farmers:** My produce (list, add with photo, remove) and Received orders (confirm, in transit, delivered, cancel).
- **Transporters:** Jobs (availability switch, claim), My deliveries (pickup, start trip, handover code + photo proof, share location, call farmer).
- **Suppliers:** My products (add with photo, delete).
- **Languages:** English, Kiswahili, Luganda for the main buttons and tabs. The Luganda text must be reviewed by a native speaker.

Also: edit produce and products, transporter earnings summary.

**Not yet:** admin (use the website), push notifications (need a Firebase project), live map, and translation of the remaining screens (farmer, transporter and supplier screens are English only).

The JavaScript bundles for Android (`expo export`) and type-checks pass; it has not been run on a device yet.

## Run it
```bash
cd native
npm install
npx expo start        # scan the QR with the Expo Go app on your phone
npx tsc --noEmit      # type check
```

## Build for Google Play (cloud build, no Android Studio)
```bash
npm i -g eas-cli
eas login
eas build -p android --profile preview      # installable APK to test
eas build -p android --profile production   # .aab for Play
eas submit -p android                       # optional; or upload the .aab by hand
```
EAS keeps your signing key. Use `eas update` for over-the-air JavaScript fixes without a new Play upload.

## One-time Supabase setting (Google sign-in)
Authentication, URL Configuration, Redirect URLs: add `agribridge://auth`.

## Important
`android.package` is `com.agribridge.app`, the same id as the Capacitor app. Use ONE of the two for the Play listing, never both. If you ship this app first, create the Play app with this build; the Capacitor build then stays only as a fallback.
