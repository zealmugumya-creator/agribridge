# AgriBridge on Google Play: closed testing

Closed testing = a private Play track for named testers. For a NEW personal developer
account Google requires 12+ testers opted in for 14 days before you can apply for
production access. Payments (MTN MoMo / Airtel) stay in "pay on delivery / bank
transfer" mode until the providers approve go-live; the app does not need live
mobile money to be tested.

## 1. Build the bundle (on your PC, in the native folder)
    npm install -g eas-cli
    eas login
    eas build --platform android --profile closed-testing
This makes a signed .aab (EAS manages the signing key; keep it, Play needs the same key forever).

## 2. Play Console (play.google.com/console)
1. Create app: name AgriBridge, package com.agribridge.app, free.
2. App content: privacy policy URL (https://agribrige.com/legal/privacy-policy.html),
   data safety form, ads = no, target audience 18+, account deletion URL (in-app: More > Delete account).
3. Testing > Closed testing > Create track > upload the .aab.
4. Testers: create an email list (12+ Gmail addresses), copy the opt-in link, send it.
5. Testers join, install from Play, and stay opted in for 14 days.
6. Dashboard > "Apply for production" once Google shows the 14-day / 12-tester counter is met.

## 3. Updating
Bump nothing by hand (`autoIncrement`), run the same build command, upload to the same track.
JS-only fixes can later go out through expo-updates (not set up yet).

## 4. Payments before go-live
Keep cash on delivery and bank transfer on. Switch mobile money on only when MTN/Airtel
production keys exist, via Render env vars, never in code.
