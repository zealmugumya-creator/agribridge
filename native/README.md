# AgriBridge native app (React Native + Expo)

Talks to the same backend and Supabase project as the website. First version covers:
sign in (email, Google), browse and search produce, cart, checkout (MTN/Airtel push-to-PIN, cash on delivery), payment wait screen, my orders, account (privacy, deletion link, sign out).

Not yet: farmer/vendor screens (listing produce), sign-up (opens the website), bank transfer, card, push notifications, Luganda/Swahili, maps, transporter features.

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
