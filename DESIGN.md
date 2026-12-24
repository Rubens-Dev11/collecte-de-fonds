---
name: Collecte de fonds de l'association
description: La cagnotte est un circuit imprimé — chaque don est un composant soudé, chaque moyen de paiement une piste de cuivre.
colors:
  solder-mask: "#0b4d33"
  solder-mask-deep: "#083826"
  solder-mask-night: "#052417"
  trace: "#1f6b4a"
  trace-dim: "#2b7a57"
  silkscreen: "#f4f1e6"
  silkscreen-2: "#b9cdbf"
  silkscreen-3: "#a3bfae"
  copper: "#d9a441"
  copper-hot: "#f0bd55"
  copper-ink: "#8a5b0e"
  paper: "#ffffff"
  laminate: "#eef2ed"
  laminate-2: "#dfe7e0"
  ink: "#0a1f17"
  ink-2: "#3f564b"
  rule: "#cbd8cf"
  led-red: "#e0483a"
  error: "#b3261e"
typography:
  display:
    fontFamily: "Chakra Petch, Bahnschrift, DIN 2014, Segoe UI, sans-serif"
    fontSize: "clamp(2rem, 1.3rem + 2.6vw, 3.4rem)"
    fontWeight: 600
    lineHeight: 1.08
    letterSpacing: "-0.01em"
  total:
    fontFamily: "Chakra Petch, Bahnschrift, DIN 2014, Segoe UI, sans-serif"
    fontSize: "clamp(2.6rem, 1.6rem + 4.6vw, 5.4rem)"
    fontWeight: 700
    lineHeight: 0.95
    letterSpacing: "-0.03em"
  body:
    fontFamily: "Atkinson Hyperlegible Next, Atkinson Hyperlegible, Segoe UI, system-ui, sans-serif"
    fontSize: "1.0625rem"
    fontWeight: 400
    lineHeight: 1.55
  data:
    fontFamily: "Atkinson Hyperlegible Mono, Cascadia Mono, Consolas, ui-monospace, monospace"
    fontSize: "0.95rem"
    fontWeight: 700
    lineHeight: 1.3
  designator:
    fontFamily: "Atkinson Hyperlegible Mono, Cascadia Mono, Consolas, ui-monospace, monospace"
    fontSize: "0.78rem"
    fontWeight: 400
    letterSpacing: "0.08em"
rounded:
  pad: "3px"
  sm: "6px"
  lg: "12px"
  full: "999px"
spacing:
  xs: "0.35rem"
  sm: "0.6rem"
  md: "1rem"
  lg: "1.75rem"
  section: "clamp(3rem, 6vw, 5.5rem)"
components:
  button-primary:
    backgroundColor: "{colors.copper}"
    textColor: "{colors.ink}"
    rounded: "{rounded.sm}"
    padding: "0.65rem 1.25rem"
    height: "2.9rem"
  button-primary-hover:
    backgroundColor: "{colors.copper-hot}"
    textColor: "{colors.ink}"
  button-ghost:
    backgroundColor: "transparent"
    textColor: "{colors.ink}"
    rounded: "{rounded.sm}"
  datasheet:
    backgroundColor: "{colors.paper}"
    textColor: "{colors.ink}"
    rounded: "{rounded.lg}"
    padding: "clamp(1.25rem, 2.2vw, 1.85rem)"
  connector:
    backgroundColor: "rgba(5, 36, 23, 0.55)"
    textColor: "{colors.silkscreen}"
    rounded: "{rounded.sm}"
  connector-active:
    backgroundColor: "rgba(217, 164, 65, 0.12)"
    textColor: "{colors.silkscreen}"
  method-pad:
    backgroundColor: "{colors.paper}"
    textColor: "{colors.ink}"
    rounded: "{rounded.sm}"
  input:
    backgroundColor: "{colors.paper}"
    textColor: "{colors.ink}"
    rounded: "{rounded.sm}"
    height: "2.9rem"
---

# Design System: Collecte de fonds de l'association

## Overview

**North star : « le circuit imprimé de la solidarité ».** La cagnotte est une carte électronique posée sur l'écran. Les pays des donateurs sont des connecteurs sur le bord gauche ; chaque moyen de paiement est une piste qui mène à la puce U1, le compte de l'association ; les contributions sont les composants soudés, listés dans une nomenclature (le registre). Une barre de 10 LED s'allume par tranche de 10 % de l'objectif.

Le site refuse le standard des cagnottes en ligne (photo de couverture, barre verte, cartes blanches, cœur). Le vert du vernis épargne domine les zones d'identité ; le papier blanc de la fiche technique porte tout ce qui se lit et se remplit. Le cuivre ne sert qu'à l'argent vivant et à l'action : le total collecté, la piste du pays choisi, le bouton « Contribuer ».

Public : la diaspora (Canada, États-Unis, Europe), souvent sur un téléphone, à qui l'on envoie le lien par WhatsApp, et les donateurs d'Afrique centrale et de l'Ouest qui paient par Mobile Money. La page doit inspirer confiance sans jargon : le circuit rend visible le trajet de l'argent.

## Colors

### Primary
- **Solder mask** (`#0b4d33`) : fond des zones d'identité (carte, sections de parcours). Trois profondeurs : `#083826` en haut de la carte, `#052417` pour l'en-tête et le pied de page.
- **Silkscreen** (`#f4f1e6`) : texte sur le vert. Secondaire `#b9cdbf`, repères et petits libellés `#a3bfae`.

### Secondary
- **Copper** (`#d9a441`) : argent vivant et action. Survol `#f0bd55`. Sur papier, le cuivre lisible est `#8a5b0e`.

### Neutral
- **Paper** (`#ffffff`) : fiche « Contribuer », blocs latéraux, tableaux.
- **Laminate** (`#eef2ed`, `#dfe7e0`) : fond des sections claires et des groupes d'options. Jamais de crème.
- **Ink** (`#0a1f17`, secondaire `#3f564b`) et **rule** (`#cbd8cf`).

### Named Rules
- **Le cuivre se mérite.** Uniquement pour un montant collecté, le trajet choisi, l'action principale, une LED allumée. Jamais pour décorer.
- **Le rouge est une LED d'erreur.** `#e0483a` / `#b3261e` n'apparaissent que pour une erreur.
- **Pas de gris sur le vert.** Les textes secondaires sur le vernis sont teintés de vert (`#b9cdbf`, `#a3bfae`).

## Typography

Display technique (Chakra Petch, repli Bahnschrift/DIN), corps très lisible (Atkinson Hyperlegible Next), chiffres et repères en Atkinson Hyperlegible Mono. Les polices sont à auto-héberger dans `static/fonts/` (CSP sans tiers) ; tant qu'elles ne sont pas installées, les replis système s'appliquent.

### Hierarchy
- **Titre de cagnotte** : display 600, `clamp(2rem, …, 3.4rem)`, équilibré.
- **Total collecté** : display 700 en cuivre, jusqu'à 5,4rem, chiffres tabulaires. Seul élément autorisé à déborder de la grille.
- **Corps** : 1,0625rem / 1,55, mesure ≤ 68ch.
- **Données** (montants, références, presets) : mono 700, chiffres tabulaires.
- **Repères** (U1, C3, M2, codes pays) : mono 0,78rem, capitales espacées 0,08em.

### Named Rules
- **Le mono mesure, il ne déguise pas.** Réservé aux montants, références, codes pays et repères de composants.

## Layout

- Conteneur 1220px. Carte : grille 7/5 (circuit + relevé à gauche, fiche à droite, collante en haut).
- Circuit : connecteurs (13rem) · pistes SVG étirées · puce U1 (12,5rem). Les pistes sont recalculées en JS sur la position réelle des connecteurs.
- Sous 900px : une colonne, ordre carte → fiche → trajet. Sous 720px : connecteurs en bande défilante, pistes masquées, bouton « Contribuer » sous le relevé, registre en lignes empilées.
- Sections : rythme `clamp(3rem, 6vw, 5.5rem)` ; alternance vernis vert / laminé clair.

## Elevation & Depth

Une seule ombre : la fiche technique posée sur la carte (`0 18px 40px -18px rgba(3,20,12,.55), 0 2px 6px rgba(3,20,12,.18)`). La puce U1 a une ombre portée courte. Les LED allumées ont une lueur cuivrée, effet de LED réel. Rien d'autre ne flotte.

## Shapes

Rayons : 3px (pastilles, broches), 6px (boutons, champs, connecteurs), 12px (fiche, blocs). Une seule épaisseur de piste (2px) pour pistes, contours de connecteurs et étapes du trajet.

**États = formes** : pastille pleine cerclée de cuivre = confirmé ; anneau = en attente (tourne en grand format) ; croix rouge = échoué ; triangle = à contrôler.

## Components

### Buttons
- **Primaire cuivre** : fond `#d9a441`, texte encre, liseré intérieur bas ; survol `#f0bd55`. Libellé d'action précis : « Contribuer 80 € ».
- **Fantôme** : bord `#cbd8cf` sur papier, bord silkscreen translucide sur le vert.

### Cards / Containers
- **Fiche « Contribuer »** (datasheet) : papier blanc, filet encre 2px sous le titre, repère « XAF · 9 % » à droite.
- **Connecteur** : bloc vernis foncé, 4 broches, nom de région + codes pays ; actif = bord et broches cuivre, pastille de sortie pleine.
- **Puce U1** : boîtier noir-vert, broches cuivre sur les côtés, point de broche 1.
- **Module** (cagnotte de projet) : ligne de nomenclature M1, M2… avec mini-barre de LED, jamais une grille de cartes identiques.

### Inputs / Fields
- Champs 2,9rem, bord `#9fb3a7`, focus vert + halo 3px. Sélecteurs à chevron dessiné. Montant en mono 1,25rem.
- **Pastilles de paiement** : logo(s) de marque + nom + détail ; cochée = bord vert + fond `#f1f7f2`.
- **Aperçu « Vous apparaîtrez »** : cadre pointillé avec pastille confirmée.

### Navigation
- En-tête vernis nuit, liens silkscreen soulignés cuivre au survol / page courante, bouton « Faire un don » cuivre.
- Onglets de région : boutons-connecteurs, `aria-selected`, flèches clavier.

## Do's and Don'ts

- **Do** montrer le trajet de l'argent pour le pays et le moyen choisis, avant le paiement.
- **Do** afficher les vrais logos des moyens de paiement (Simple Icons CC0 ou tuiles typographiques aux couleurs de la marque).
- **Do** garder le registre lisible : nom ou « Anonyme », code pays, moyen, montant ou « montant masqué ».
- **Don't** utiliser de crème, de serif éditorial, de dégradé de texte ou de cartes icône + titre + texte identiques.
- **Don't** utiliser d'emoji ou de glyphes Unicode comme icônes (✓, ⇄…) ; dessiner en SVG au même trait.
- **Don't** mettre du cuivre sur un élément qui ne représente ni de l'argent ni l'action principale.
- **Don't** inventer de preuves (témoignages, chiffres, logos de partenaires) : tout ce qui n'existe pas encore reste un emplacement « à remplacer ».
