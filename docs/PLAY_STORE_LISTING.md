# AgriBridge: Google Play listing and data-safety answers

Copy these into Play Console. Check each answer against what the app really does before you submit; Google can remove apps whose declarations are wrong.

## Store listing

- **App name (30 characters max):** AgriBridge
- **Short description (80 max):** Buy and sell farm produce across Uganda. Pay with MTN or Airtel Money.
- **Full description:**
  AgriBridge connects farmers, vendors and buyers across Uganda in one marketplace.

  - Browse fresh produce, animals and farm supplies near you
  - Farmers list what they have; buyers order in a few taps
  - Pay with MTN Mobile Money, Airtel Money, bank transfer or cash on delivery
  - Track every order and see current market prices
  - Works in English, Luganda and Swahili
  - USSD access for phones without internet

  AgriBridge is for people aged 18 and over.
- **Category:** Shopping (or Business)
- **Contact email:** agribrige@gmail.com
- **Website:** https://agribrige.com
- **Privacy policy:** https://agribrige.com/legal/privacy-policy.html
- **Graphics you still need to make:** icon 512x512 (use `static/icon-512.png`), feature graphic 1024x500, at least 2 phone screenshots.

## App access (for reviewers)

The app needs sign-in. Create one buyer test account and one farmer test account in production, with pretend data, and paste the email and password into **App content, App access**. Do not use your admin account.

## Content rating

Answer the questionnaire honestly. Expect: user-generated content (listings, reviews), real-money purchases of physical goods, location sharing. No violence, gambling or adult content.

## Data safety (what AgriBridge collects)

| Data | Collected | Why | Shared with |
|---|---|---|---|
| Name, email, phone number | Yes | Account, orders, delivery contact | Service providers (database, SMS) |
| Address / approximate and precise location | Yes, optional | Delivery and nearby listings | Service providers |
| Purchase history and payment status | Yes | Orders and receipts | Payment providers (MTN, Airtel, bank) |
| Photos | Yes, optional | Product listings | Service providers (storage) |
| Messages and support requests | Yes | Support and disputes | Service providers |
| Device or other IDs | Only if push notifications are added | Notifications | Firebase |

Also declare:
- Data is encrypted in transit (HTTPS).
- Users can request deletion: in the app (Settings, Delete my account) and on the web at https://agribrige.com/delete-account.
- Card numbers are never collected or stored by AgriBridge.
- Review this table again whenever you add analytics, ads, Google sign-in or push notifications.
