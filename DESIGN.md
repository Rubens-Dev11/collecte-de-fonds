---
name: Collecte de fonds de l'association
description: La cagnotte se lit comme une poche d'épargne partagée — un solde blanc sur dégradé violet, des cartes blanches très arrondies.
colors:
  violet-950: "#170a45"
  violet-800: "#2f0fa8"
  violet-700: "#4a1fd6"
  violet-600: "#5b2df0"
  violet-500: "#7a52ff"
  violet-300: "#b9a4ff"
  violet-200: "#d9cdff"
  violet-100: "#ece6ff"
  violet-50: "#f6f3ff"
  hero-mid: "#5e30f2"
  hero-light: "#8c68ff"
  hero-end: "#b39cff"
  ink: "#14102b"
  ink-2: "#4b4566"
  ink-3: "#66607f"
  line: "#e6e0f7"
  line-2: "#d4cbee"
  paper: "#ffffff"
  page: "#f5f3fb"
  pill-black: "#0f0b1e"
  pill-black-hover: "#2a2540"
  ok: "#0f8a55"
  ok-bg: "#e5f6ee"
  error: "#c8243f"
  error-bg: "#fdecef"
  warn: "#8a5300"
  warn-bg: "#fff3df"
typography:
  balance:
    fontFamily: "Segoe UI Variable Display, Segoe UI, system-ui, -apple-system, Helvetica Neue, Arial, sans-serif"
    fontSize: "clamp(2.9rem, 1.9rem + 4.6vw, 5rem)"
    fontWeight: 750
    lineHeight: 1
    letterSpacing: "-0.04em"
  title:
    fontFamily: "Segoe UI Variable Display, Segoe UI, system-ui, sans-serif"
    fontSize: "clamp(2rem, 1.3rem + 2.8vw, 3.4rem)"
    fontWeight: 700
    lineHeight: 1.15
    letterSpacing: "-0.035em"
  body:
    fontFamily: "Segoe UI Variable Text, Segoe UI, system-ui, sans-serif"
    fontSize: "1.0625rem"
    fontWeight: 400
    lineHeight: 1.55
  label:
    fontFamily: "Segoe UI Variable Text, Segoe UI, system-ui, sans-serif"
    fontSize: "0.92rem"
    fontWeight: 650
rounded:
  sm: "12px"
  md: "18px"
  lg: "28px"
  pill: "999px"
spacing:
  sm: "0.6rem"
  md: "1rem"
  lg: "1.5rem"
  section: "clamp(2.75rem, 6vw, 5rem)"
components:
  button-primary:
    backgroundColor: "{colors.pill-black}"
    textColor: "{colors.paper}"
    rounded: "{rounded.pill}"
    padding: "0.6rem 1.35rem"
    height: "2.9rem"
  button-primary-hover:
    backgroundColor: "{colors.pill-black-hover}"
  button-soft:
    backgroundColor: "{colors.violet-100}"
    textColor: "{colors.violet-800}"
    rounded: "{rounded.pill}"
  card:
    backgroundColor: "{colors.paper}"
    textColor: "{colors.ink}"
    rounded: "{rounded.lg}"
    padding: "clamp(1.25rem, 2.4vw, 1.85rem)"
  action-tile:
    backgroundColor: "{colors.paper}"
    textColor: "{colors.ink}"
    rounded: "{rounded.md}"
  input:
    backgroundColor: "{colors.page}"
    textColor: "{colors.ink}"
    rounded: "14px"
    height: "3rem"
  preset:
    backgroundColor: "{colors.violet-50}"
    textColor: "{colors.violet-800}"
    rounded: "{rounded.pill}"
---

# Design System: Collecte de fonds de l'association

## Overview

**North star : « la poche commune ».** La cagnotte se lit comme une poche d'épargne partagée dans une
application bancaire : le solde collecté en grand, une poche translucide qui dit où on en est, des tuiles
pour choisir comment donner, puis des cartes blanches pour agir. Inspiration : une maquette d'application
d'épargne sur Dribbble ([Fintech Smart Saving App UI](https://dribbble.com/shots/27204533-Fintech-Smart-Saving-App-UI)),
transposée au don, sans en reprendre les écrans.

Public : la diaspora (Canada, États-Unis, Europe), surtout sur téléphone, qui reçoit le lien par WhatsApp,
et les donateurs d'Afrique qui paient par Mobile Money. Le site doit avoir l'air d'une application de
paiement sérieuse, et ne montrer que ce qui est vrai : aucun moyen de paiement fictif, aucun chiffre inventé.

## Colors

- **Dégradé violet** (`#4a1fd6` → `#5e30f2` → `#8c68ff` → `#b39cff`, de haut en bas) : le héros de chaque page et l'en-tête.
- **Blanc** : texte sur le violet, cartes, tuiles d'action.
- **Noir pilule** (`#0f0b1e`) : l'action principale (« Contribuer », « Faire un don »), l'onglet actif, l'élément actif de la barre mobile.
- **Violet clair** (`#ece6ff`, `#f6f3ff`) : pastilles d'icônes, montants suggérés, sections teintées.
- **Encre** (`#14102b`, `#4b4566`, `#66607f`) : texte sur blanc, toujours teinté de violet, jamais gris neutre.
- **Vert / rouge / ambre** : uniquement pour un statut (paiement sécurisé, erreur, à contrôler).

### Named Rules
- **Le noir agit.** Seule l'action principale est noire ; tout le reste est blanc ou violet clair.
- **Le blanc compte.** Les montants importants sont blancs sur violet (solde) ou encre sur blanc (registre).

## Typography

Polices système (CSP sans ressource tierce) : Segoe UI Variable sous Windows, la police système ailleurs.
Chiffres tabulaires partout où il y a des montants.

- **Solde** : 750, jusqu'à 5rem, `-0.04em`. Le seul élément aussi grand de la page.
- **Titres de page** : 700, jusqu'à 3,4rem, `-0.035em`, équilibrés.
- **Corps** : 1,0625rem / 1,55 ; libellés 0,92rem 650.

## Layout

- Conteneur 1180px. Héros en deux colonnes : solde + poche + tuiles + trajet à gauche, carte « Contribuer » à droite.
- Sous 880px : une colonne (solde → formulaire → trajet), navigation dans une barre flottante en bas.
- Le héros violet se termine par de grands arrondis (jusqu'à 48px) sur le fond lavande de la page.

## Elevation & Depth

- Cartes : `0 1px 2px` + `0 14px 34px -16px` violet nuit à 22 %.
- Carte « Contribuer » et tuiles au survol : ombre flottante `0 32px 64px -28px` à 55 %.
- Poche et barre mobile : verre dépoli (`backdrop-filter: blur`), seul usage du flou.

## Shapes

Rayons 12 / 18 / 28px et pilules. Icônes dessinées en SVG au même trait (1,8px), dans des pastilles rondes violet clair.

## Components

- **Solde** : propriétaire de la cagnotte + bouton partager, titre, total, objectif.
- **Poche** : icône cible, « X % de l'objectif », « Il manque … », jours restants, barre `<progress>`.
- **Tuiles d'action** : une par moyen de paiement ouvert ; un clic choisit ce moyen dans le formulaire.
- **Carte « Contribuer »** : pays, montant + devise, montants suggérés en pilules, moyens de paiement en lignes avec logos, options, aperçu de la ligne du registre, bouton noir.
- **État « Les paiements ouvrent bientôt »** : remplace le formulaire tant qu'aucun prestataire n'est branché.
- **Trajet du don** : quatre étapes numérotées dans des pastilles, la dernière pleine.
- **Poches de projet** : liste de lignes (icône, titre, barre, montant, pourcentage).
- **Registre** : relevé (avatar initiale, nom, pays · moyen · date, montant ou « montant masqué »).
- **Barre mobile** : quatre icônes, l'active dans un rond noir.

## Do's and Don'ts

- **Do** n'afficher que les moyens de paiement réellement configurés.
- **Do** afficher les vrais logos des moyens de paiement.
- **Don't** inventer de contributions, de témoignages ou de chiffres : vides, les compteurs restent à zéro.
- **Don't** utiliser d'étiquette au-dessus des titres, de texte en dégradé ou d'emoji comme icône.
- **Don't** mettre de style en ligne (CSP) : les largeurs de progression passent par `<progress>`.
