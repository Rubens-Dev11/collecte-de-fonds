# Product

<!-- impeccable:product-schema 1 -->

## Platform

web

## Users

- **Diaspora donors** (Canada, United States, Europe) who receive the link, usually on WhatsApp, and want to send money home to a cause they trust without a bank trip or a Western Union counter. They pay by card, PayPal, bank transfer or crypto, in their own currency, often from a phone.
- **Donors in Africa** (Cameroon first, then CEMAC and UEMOA) paying by Orange Money, MTN MoMo or Wave, in francs CFA.
- **The association's team** (one person at first): publishes cagnottes, follows contributions, confirms bank transfers, records withdrawals to the association's accounts.

## Product Purpose

The fundraising site of one association that funds technology projects (training, equipment, innovation). It works like a public cagnotte: a goal (e.g. 5 000 000 FCFA), a deadline, a live total, and a public list of who gave what, so every contributor can check that their money arrived. Success = a diaspora visitor who opens the link understands the cause, picks a payment method they already use in their country, and completes a contribution in under two minutes; the team can trace every franc to a contributor and a receiving account.

## Positioning

Not a generic crowdfunding platform: one association, its own cagnottes, its own accounts. Every payment route a Cameroonian family network actually uses (diaspora card/PayPal/transfer, local Mobile Money, Wave, crypto) lands in one traceable ledger, with the money-flow explained country by country.

## Operating Context

- Links are shared on WhatsApp and social networks; most first visits are on a phone (inferred from the user's reference and audience; not measured).
- Donors abroad pay in CAD, USD, EUR, GBP…; local donors pay in XAF/XOF. Amounts are always charged in the donor's chosen currency; conversion is indicative only.
- Bank transfers are confirmed manually by the team against a unique reference; online payments are confirmed server-to-server with the provider.
- Reference the user gave for the expected experience (not to copy): https://pay.payremits.com/c/PXS5EVVRZAPG — contributor list with country and message, "pay from" country choice, anonymity and hide-amount options, share by link and WhatsApp, payment method logos, fees shown plainly.

## Capabilities and Constraints

- Django 5.2 server-rendered site, strict CSP (no inline scripts or styles, no third-party resources), PostgreSQL, Redis, Docker Compose + Caddy.
- Cagnottes: one general cagnotte featured, plus one cagnotte per project, each with goal, deadline and contributors (user decision, 2026-12-24).
- Payment methods: card (Stripe, Flutterwave, CinetPay), PayPal, Orange Money / MTN MoMo (CinetPay, Flutterwave), Wave, crypto (NOWPayments, BTCPay Server), bank transfer (manual, unique reference).
- Contributors may give anonymously or hide the amount; the public list respects both.
- Team-only accounts with mandatory MFA; no public sign-up.
- The association has **no receiving account yet** (user, 2026-12-24): documentation must say which accounts to open and in which order.
- Legal texts (terms, privacy) are provided by the user at the end; current pages are provisional.

## Brand Commitments

- No name, logo or colours exist yet (user, 2026-12-24): the identity is to be created and stays easy to replace (name via `ORGANIZATION_NAME`).
- Language: French first.
- Payment brand logos (Visa, Mastercard, PayPal, Orange Money, MTN MoMo, Wave…) are wanted so donors recognise their method at a glance.

## Evidence on Hand

None yet (user, 2026-12-24): no photos of activities, no registration number, no past achievements, no partners. Future work must not fabricate any of them; use clearly marked placeholders ("à remplacer") instead. Demo cagnottes and contributors in the seed data are synthetic and must stay labelled as demo.

## Product Principles

1. Every franc is traceable: who gave, how much (unless hidden), by which route, into which account.
2. Pay the way you already pay: the donor's country decides which methods and currency come first.
3. Explain the money's journey plainly, country by country, before asking for it.
4. Trust is shown, not claimed: real numbers, real contributors, honest placeholders.
5. One association, one ledger: no marketplace features.

## Accessibility & Inclusion

- French copy, readable on low-end Android phones and slow connections (inferred from the audience; keep pages light).
- Payment choices must be recognisable without reading (logos) and operable by keyboard and screen reader.
