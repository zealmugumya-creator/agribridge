# AgriBridge native app (React Native + Expo)

Talks to the same backend and Supabase project as the website.

**Included**
- Sign in (email, Google) and **sign-up with the legal-consent step** (same terms versions the website records).
- Browse/search produce, cart, checkout with MTN or Airtel push-to-PIN, card (opens the secure payment page), bank transfer (shows your bank details), cash on delivery, payment wait screen.
- My orders, account, privacy policy and account-deletion links.
- **Farmers** also get *My produce* (list, add, remove) and *Received* (confirm, in transit, delivered, cancel).

**Not yet:** transporter and supplier screens, admin, photo upload for listings, push notifications, Luganda/Swahili, maps and delivery tracking, receipts.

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
