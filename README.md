# Collecte — la cagnotte de votre association

Site de collecte d'**une seule association** qui finance ses projets technologiques. Le principe est celui
d'une cagnotte : un objectif (par exemple **5 000 000 FCFA**), une date de fin, un compteur qui monte, et un
**registre public** qui montre qui a donné, depuis quel pays et combien. Deux niveaux :

- **la cagnotte générale**, mise en avant sur l'accueil, qui finance l'ensemble des actions ;
- **une cagnotte par projet** (laboratoire informatique, bootcamp, hackathon…), chacune avec son objectif et
  son registre.

On donne depuis **n'importe quel pays** : carte Visa / Mastercard, Apple Pay, Google Pay, PayPal, **virement
bancaire**, Orange Money, MTN MoMo, Wave et cryptomonnaies. Les donateurs n'ont pas besoin de compte. Seule
l'équipe de l'association se connecte, avec double authentification.

> **Ce README répond à quatre questions** : que fait l'application ([fonctionnalités](#1-fonctionnalités)),
> avec quoi elle est construite ([services](#2-services-utilisés) et [Docker](#3-docker--les-services-installés)),
> **comment l'argent d'un donateur de la diaspora arrive jusqu'à nous** ([comptes à ouvrir](#4-où-arrive-largent--les-comptes-à-ouvrir)
> et [parcours détaillés](#5-parcours-détaillés-de-largent)), et comment on garde une trace de chaque franc
> ([traçabilité](#6-traçabilité--qui-a-donné-quoi-et-où-est-largent)).

## 0. État du projet (à lire en premier)

**Aucune simulation.** Le site n'affiche que les moyens de paiement réellement branchés, c'est-à-dire ceux
dont les clés sont configurées. Il n'y a ni faux prestataire, ni fausses contributions, ni faux chiffres :
le compteur et le registre partent de zéro et ne bougent qu'avec des paiements confirmés par un prestataire.
Le fournisseur fictif `sandbox` n'existe que pour la suite de tests automatisés (`config/test_settings.py`) :
aucune variable d'environnement ne peut l'activer sur le site (un test le vérifie).

| Élément | État | Qui s'en charge |
|---|---|---|
| Code des paiements : Flutterwave, CinetPay, PayPal, Stripe, Wave, NOWPayments, BTCPay, virement | Prêt, couvert par 171 tests automatisés | Développeur |
| Compte **Flutterwave** (mode test, puis activation) | À créer | Association |
| Clés dans `.env` / `.env.production` (jamais commitées, jamais envoyées par message) | À copier | Association ou développeur |
| Adresse publique en HTTPS (domaine + serveur) | Manquante | Association + développeur ([section 11](#11-déploiement-en-production)) |
| Dossier de l'association et compte bancaire | Manquants | Association ([section 4](#4-où-arrive-largent--les-comptes-à-ouvrir)) |
| Pages légales : conditions, confidentialité, remboursement | Provisoires | Association (fournit ses documents) |
| Nom et logo | Provisoires (`ORGANIZATION_NAME`, `templates/includes/logo.svg`) | Association |

**Ce que voit un visiteur selon la configuration**

| Configuration | Ce qui s'affiche |
|---|---|
| Aucune clé de prestataire | La carte « Contribuer » indique « Les paiements ouvrent bientôt ». Aucun don ne peut être créé |
| Clé **de test** Flutterwave (`FLWSECK_TEST-…`) | Formulaire complet, vraie page de paiement Flutterwave, bandeau « Recette : aucune somme n'est débitée » |
| Clé **live** Flutterwave (`FLWSECK-…`) | Vrais dons, plus de bandeau |

**Premier point à vérifier par le développeur** : l'intégration Flutterwave utilise l'**API v3** (clé secrète
`FLWSECK…`, `https://api.flutterwave.com/v3`). Flutterwave a lancé une API v4 (OAuth : *Client ID* et
*Client Secret*) et annonce que la v3 reste maintenue ([annonce v4](https://dev.to/flutterwaveeng/introducing-the-flutterwave-v4-api-faster-safer-easier-to-integrate-2dc9),
[environnements](https://developer.flutterwave.com/docs/environments)). Si le tableau de bord du compte
créé n'affiche que des identifiants v4, il faut ajouter un fournisseur v4 à côté de
`apps/payments/providers/flutterwave.py` (même interface : `create_checkout`, `fetch_status`,
`parse_webhook`). Les autres points à valider sont listés en [section 10](#points-à-valider-avec-vos-comptes-réels).

---

## Sommaire

0. [État du projet](#0-état-du-projet-à-lire-en-premier)
1. [Fonctionnalités](#1-fonctionnalités)
2. [Services utilisés](#2-services-utilisés)
3. [Docker : les services installés](#3-docker--les-services-installés)
4. [Où arrive l'argent : les comptes à ouvrir](#4-où-arrive-largent--les-comptes-à-ouvrir)
5. [Parcours détaillés de l'argent](#5-parcours-détaillés-de-largent)
6. [Traçabilité : qui a donné quoi, et où est l'argent](#6-traçabilité--qui-a-donné-quoi-et-où-est-largent)
7. [Démarrage en local et vrais paiements (Flutterwave pas à pas)](#7-démarrage-en-local-et-vrais-paiements)
8. [Architecture technique](#8-architecture-technique)
9. [Sécurité](#9-sécurité)
10. [Configurer les fournisseurs de paiement](#10-configurer-les-fournisseurs-de-paiement)
11. [Déploiement en production](#11-déploiement-en-production)
12. [Design](#12-design)
13. [Cadre réglementaire](#13-cadre-réglementaire-à-faire-valider-par-un-juriste)
14. [Pistes d'évolution](#14-pistes-dévolution)

---

## 1. Fonctionnalités

### Pour les donateurs

| Fonctionnalité | Ce que voit le donateur | Comment c'est fait |
|---|---|---|
| **Cagnotte avec objectif** | Total collecté en grand, « sur 5 000 000 FCFA », barre de 10 LED, nombre de contributions, de pays et de jours restants | `Campaign.progress()` additionne les dons confirmés de chaque devise et les convertit au taux du jour (`apps/campaigns/models.py`) |
| **« Vous donnez depuis »** | Choix du pays (Canada, États-Unis, France, Belgique, Cameroun, Sénégal…), la devise s'adapte (CAD, USD, EUR, XAF…) | `apps/core/geo.py` : pays → devise payable ; pays pré-sélectionné par l'en-tête Cloudflare `CF-IPCountry` ou la langue du navigateur |
| **Le trajet de votre don** | Quatre étapes qui changent selon le moyen choisi : vous payez → le prestataire encaisse → l'argent arrive sur le compte de l'association → c'est tracé | `apps/core/flows.py` (contenu) et `static/js/app.js` ; les tuiles « Carte », « Mobile Money »… du solde préselectionnent le moyen (et la devise où il est ouvert) |
| **Moyens de paiement avec logos** | Seuls les moyens disponibles dans la devise choisie s'affichent | `apps/payments/routing.py` choisit un fournisseur configuré qui accepte la devise ; logos dans `static/img/pay/` |
| **Montants suggérés et équivalent** | 10 / 25 / 50 / 100 $, 2 000 / 5 000 FCFA… et « ≈ 52 477 FCFA pour la cagnotte » | `apps/core/money.py` (montants par devise) et taux du service `rates` |
| **Options** | Contribuer anonymement, masquer le montant, laisser un message, donner au nom de quelqu'un | Champs `is_anonymous`, `hide_amount`, `message`, `in_honor_of` du modèle `Donation` |
| **Aperçu** | « Vous apparaîtrez dans le registre : Awa N. · Canada · 50 $ CA » avant de payer | Calculé en direct dans le navigateur |
| **Virement bancaire** | Coordonnées du compte de l'association et une **référence unique** à mettre dans le motif, à l'écran et par e-mail | Fournisseur `bank_transfer` (`apps/payments/providers/bank_transfer.py`), confirmation par l'équipe |
| **Reçu** | E-mail avec la référence, le montant exact et le moyen | `apps/payments/services.py` |
| **Registre public** | Liste des contributions confirmées : nom ou « Anonyme », pays, moyen, montant ou « montant masqué », message. Tri « Récents / Plus gros montants », filtre par pays | `contributors()` dans `apps/campaigns/views.py` |
| **Partage** | Bouton WhatsApp et copie du lien | Lien `wa.me` simple, sans script tiers |
| **« Comment donner »** | Pour chaque région (Amérique du Nord, Europe, Afrique centrale, Afrique de l'Ouest, ailleurs) : chaque moyen, son délai, où arrive l'argent | Page `/comment-donner/` |
| **Convertisseur** | Toutes les devises du monde, vers ou depuis le franc CFA | `apps/payments/converter.py` |

### Pour l'équipe de l'association

| Fonctionnalité | Détail |
|---|---|
| **Espace association** | Fonds collectés par devise, cagnottes, derniers dons (avec e-mail, pays, référence), retraits |
| **Virements à rapprocher** | Liste des virements annoncés. On saisit le montant réellement reçu et la référence du relevé : le don est confirmé, comptabilisé, et le reçu part. Double authentification obligatoire, action tracée |
| **Export du registre (CSV)** | Tous les dons confirmés avec référence, date, montant, devise, moyen, prestataire, référence prestataire, donateur, pays, options. Ouvre correctement dans Excel ; formules neutralisées |
| **Création et publication des cagnottes** | Objectif, devise, date de fin, image, « mise en avant » (devient la cagnotte générale) |
| **Retraits (règle des quatre yeux)** | Enregistrement, approbation et confirmation par des personnes différentes |
| **Administration Django** | Contrôle des dons « à contrôler », équipe, journal d'audit |

---

## 2. Services utilisés

### Services externes (à ouvrir selon vos besoins)

| Service | Sert à | Obligatoire ? |
|---|---|---|
| **Banque au Cameroun** (compte de l'association) | Recevoir les reversements de tous les prestataires et les virements directs | **Oui** |
| **Flutterwave** | Cartes (dont cartes étrangères), Mobile Money, plusieurs pays africains | Oui, au moins un agrégateur |
| **CinetPay** | Orange Money, MTN MoMo, Moov, cartes, Wave en XAF/XOF | Conseillé en second agrégateur |
| **PayPal Business** | Dons PayPal de la diaspora en USD, EUR, GBP, CAD… | Conseillé pour la diaspora |
| **Wave Business** | Paiement Wave | Selon disponibilité pour votre compte |
| **Stripe** | Cartes, Apple Pay, Google Pay dans 37 devises | Seulement avec une entité dans un pays pris en charge |
| **NOWPayments** ou **BTCPay Server** | Cryptomonnaies | Optionnel (voir le [cadre réglementaire](#13-cadre-réglementaire-à-faire-valider-par-un-juriste)) |
| **ExchangeRate-API** (open.er-api.com) | Taux de change indicatifs, sans clé | Oui (gratuit) |
| **Serveur SMTP** (Brevo, Mailjet, Amazon SES, celui de votre hébergeur…) | Reçus, instructions de virement, e-mails de l'équipe | Oui en production |
| **Cloudflare Turnstile** | Anti-robots sur le formulaire de don | Optionnel |
| **Nom de domaine + serveur VPS** | Héberger le site en HTTPS | Oui en production |

### Pile logicielle

| Couche | Choix | Raison |
|---|---|---|
| Langage | **Python 3.12** | Écosystème solide pour la finance |
| Framework | **Django 5.2 LTS** | Sécurité par défaut (CSRF, ORM, échappement), admin intégré, support jusqu'en 2028 |
| Comptes | **django-allauth 65** | Équipe uniquement, double authentification (TOTP, passkeys) |
| Base de données | **PostgreSQL 17** | Verrous fiables, triggers d'immuabilité du grand livre |
| Cache | **Redis 7** | Limitation de débit partagée |
| Interface | Gabarits Django, CSS et JS maison | Zéro script tiers, politique de sécurité (CSP) stricte |
| Serveur | **Gunicorn** + **WhiteNoise** derrière **Caddy** | HTTPS automatique (Let's Encrypt) |
| Bibliothèques | `stripe`, `requests`, `django-csp`, `django-ratelimit`, `django-environ`, `argon2-cffi`, `psycopg`, `Pillow` | Voir `pyproject.toml` |

---

## 3. Docker : les services installés

`docker compose up -d --build` démarre **six conteneurs**. Vous n'installez rien d'autre sur le serveur
que Docker.

| Service | Image | Rôle | Exposé |
|---|---|---|---|
| `caddy` | `caddy:2-alpine` | Porte d'entrée HTTPS : certificat Let's Encrypt automatique, compression, sert les images publiques | Ports **80** et **443** |
| `web` | construite depuis `Dockerfile` | L'application Django servie par **Gunicorn** (3 processus). Applique les migrations au démarrage. Sert le CSS/JS via WhiteNoise | Interne (8000) |
| `db` | `postgres:17-alpine` | Base de données : dons, cagnottes, grand livre, journal d'audit | Interne |
| `redis` | `redis:7-alpine` | Compteurs de limitation de débit (anti-abus), sans persistance | Interne |
| `reconcile` | même image que `web` | Toutes les 5 minutes : relit chez les prestataires les dons en attente (webhook perdu), passe en « expiré » les virements jamais reçus, vérifie l'équilibre du grand livre | Aucun |
| `rates` | même image que `web` | Une fois par jour : met à jour les taux de change | Aucun |

Volumes persistants : `pgdata` (base de données), `media` (images des cagnottes), `caddy_data`
(certificats). **Ce sont eux qu'il faut sauvegarder.**

**Ce que contient l'image `web`** : Python 3.12 slim, [uv](https://docs.astral.sh/uv/) pour installer les
dépendances figées de `uv.lock`, le code, les fichiers statiques compilés. Elle tourne sous un utilisateur
non root, en lecture seule, sans privilèges (`cap_drop: ALL`, `no-new-privileges`). Aucun secret n'est copié
dans l'image : tout vient de `.env.production`.

Commandes utiles :

```powershell
docker compose up -d --build
```

```powershell
docker compose exec web python manage.py createsuperuser
```

```powershell
docker compose logs -f web reconcile
```

```powershell
docker compose exec db pg_dump -U collecte collecte > sauvegarde.sql
```

---

## 4. Où arrive l'argent : les comptes à ouvrir

### Le principe : un seul compte central

Quel que soit le moyen de paiement, **l'argent finit sur le compte bancaire de l'association au
Cameroun**. Les prestataires (Flutterwave, CinetPay, PayPal…) encaissent pour vous, gardent les fonds
quelques jours sur votre « solde marchand », puis les **reversent** sur ce compte. Seuls le virement
bancaire (direct) et la crypto (portefeuille) font exception.

```mermaid
flowchart LR
  subgraph Donateurs
    A1[Carte Visa / Mastercard<br>Canada, USA, Europe]
    A2[PayPal]
    A3[Orange Money / MTN MoMo<br>Cameroun, CEMAC]
    A4[Wave]
    A5[Virement bancaire<br>SEPA / SWIFT / local]
    A6[Crypto]
  end
  subgraph Prestataires
    P1[Flutterwave / CinetPay<br>solde marchand]
    P2[PayPal Business]
    P3[Wave Business]
    P6[NOWPayments / BTCPay]
  end
  B[(Compte bancaire<br>de l'association<br>XAF, Cameroun)]
  W[(Portefeuille crypto<br>de l'association)]
  A1 --> P1
  A3 --> P1
  A2 --> P2
  A4 --> P3
  A6 --> P6
  P1 -- reversement --> B
  P2 -- retrait --> B
  P3 -- retrait --> B
  A5 -- direct, avec référence --> B
  P6 --> W
  B --> R[Projets<br>retraits validés à 2]
```

> **Faut-il un compte Mobile Money spécifique ?** Non, si vous passez par un agrégateur (Flutterwave ou
> CinetPay), ce que fait l'application. C'est l'agrégateur qui a les contrats marchands avec Orange et MTN :
> les donateurs paient « l'agrégateur », qui vous reverse sur votre compte bancaire (ou sur un numéro
> Mobile Money marchand si vous le préférez). Vous n'avez à ouvrir un compte marchand Orange Money ou
> MoMo Pay en direct que si vous voulez vous passer d'agrégateur, ce que l'application ne gère pas.
>
> **Faut-il un compte bancaire pour recevoir les virements ?** Oui : c'est le compte central. Le même compte
> reçoit les virements directs des donateurs et les reversements des prestataires.

### Dans quel ordre ouvrir les comptes

| # | Compte | Pourquoi | Ce qu'on vous demandera en général |
|---|---|---|---|
| 0 | **Existence légale de l'association** | Tous les comptes ci-dessous sont au nom de l'association, jamais d'une personne | Récépissé de déclaration, statuts, procès-verbal de l'assemblée constitutive, liste du bureau, NIU (numéro d'identifiant unique) |
| 1 | **Compte bancaire de l'association, en XAF** | Compte central : reçoit tous les reversements et les virements directs. Indispensable pour ouvrir les comptes 2 à 5 | Les pièces ci-dessus, pièces d'identité et justificatifs de domicile des signataires, plan de localisation. Demandez **au moins deux signataires** et l'accès en ligne aux relevés |
| 2 | **Compte marchand Flutterwave** (et idéalement **CinetPay** en second) | Encaisse cartes (dont cartes étrangères de la diaspora) et Mobile Money, reverse sur le compte 1 | Vérification de l'entité (KYB) : documents de l'association, RIB du compte 1, **site en ligne avec conditions générales, politique de confidentialité et de remboursement**. C'est pour cela que les documents légaux du site devront être prêts avant l'ouverture |
| 3 | **PayPal Business** | Pour la diaspora qui a déjà PayPal | Les retraits depuis un compte PayPal camerounais vers une banque locale sont limités et mal documentés : **à confirmer avec PayPal avant d'en dépendre** |
| 4 | **Wave Business** | Pour les donateurs Wave | Au Cameroun, Wave opère via la CBC (autorisation COBAC de juin 2025) : l'accès marchand et l'API sont à négocier. Sinon, Wave reste accessible via CinetPay en XOF |
| 5 | **Stripe** (optionnel) | Cartes dans 37 devises, Apple Pay, Google Pay | Stripe n'ouvre pas de compte à une entité basée au Cameroun. Possible seulement si une **association sœur** existe dans un pays pris en charge (France, Belgique, Canada, États-Unis…), avec son propre compte bancaire là-bas |
| 6 | **Portefeuille crypto** (optionnel) | Reçoit les dons en crypto | À faire valider juridiquement (règles CEMAC). Portefeuille multi-signature conseillé |
| 7 | **Compte en devises / relais diaspora** (optionnel) | Recevoir des virements en EUR ou USD sans conversion immédiate | Les comptes en devises sont encadrés par la réglementation des changes CEMAC : à voir avec votre banque. Sans cela, un virement en euros arrive en XAF, converti à la parité fixe (1 € = 655,957 FCFA) |

**Configuration minimale pour démarrer** : comptes 0, 1 et 2. Vous couvrez alors les cartes du monde entier
(diaspora), le Mobile Money (Afrique) et le virement bancaire. PayPal, Wave et crypto s'ajoutent ensuite.

**Règle de prudence** : réglez les reversements des agrégateurs **au plus court** (quotidien ou à
seuil) et n'y laissez pas dormir d'argent. En septembre 2025, CinetPay a subi une cyberattaque et des
marchands ont attendu des mois pour récupérer leurs fonds ([TechCabal, février 2026](https://techcabal.com/2026/02/01/cinetpay-cyberattack/)).
Deux agrégateurs configurés permettent aussi de basculer automatiquement si l'un tombe : l'application
essaie le suivant dans `PAYMENTS["ROUTING"]`.

### Configurer les comptes dans l'application

- Clés des prestataires : variables `FLUTTERWAVE_*`, `CINETPAY_*`, `PAYPAL_*`… dans `.env.production`
  (voir `.env.example`).
- **Coordonnées bancaires du virement** : `BANK_TRANSFER_ACCOUNTS`, un compte par devise acceptée, en JSON :

```
BANK_TRANSFER_ACCOUNTS=[{"currency":"XAF","holder":"ASSOCIATION …","bank":"…","account_number":"…","bic":"…"},{"currency":"EUR","holder":"ASSOCIATION …","bank":"…","iban":"…","bic":"…"}]
```

  Champs possibles : `currency`, `holder`, `bank`, `iban`, `bic`, `account_number`, `routing_number`,
  `bank_code`, `branch_code`, `rib_key`, `address`. Une devise sans compte = le virement n'est pas proposé
  dans cette devise. Le fichier `.env` de développement contient des coordonnées **fictives**, marquées
  « exemple, à remplacer ».

---

## 5. Parcours détaillés de l'argent

Chaque parcours suit les mêmes quatre étapes : **vous payez → le prestataire encaisse → l'argent arrive →
c'est tracé**. Les délais de reversement et les frais dépendent de votre contrat avec chaque prestataire :
reportez-les ici quand vous les aurez.

### Depuis le Canada ou les États-Unis

**Par carte Visa / Mastercard** (le plus simple)

1. Awa, à Montréal, choisit « Vous donnez depuis : Canada ». Le formulaire propose la devise payable la
   plus proche : **CAD** si Stripe est configuré, sinon **USD** (Flutterwave encaisse USD, EUR, GBP, XAF…).
   Sa banque convertit alors ses dollars canadiens.
2. Elle choisit 50 $, « Carte bancaire », saisit son e-mail. L'application crée le don avec une référence
   unique (`CF…`, 20 caractères) et l'envoie sur la **page de paiement hébergée** du prestataire.
3. Elle saisit sa carte chez le prestataire ; sa banque lui demande de confirmer (3-D Secure).
4. Le prestataire notifie l'application (webhook). L'application **relit elle-même le statut** chez le
   prestataire et vérifie montant et devise au centime près. Le don passe « payé », une écriture est passée
   au grand livre, le reçu part par e-mail, la ligne « Awa N. · Canada · 50 $US » apparaît au registre.
5. Les fonds sont sur le solde marchand Flutterwave (ou Stripe), puis **reversés sur le compte bancaire
   de l'association**, frais déduits.

**Par PayPal** : même parcours, sur la page PayPal (compte PayPal ou carte). Les fonds arrivent sur le
compte **PayPal Business** de l'association, puis sont retirés vers le compte bancaire.

**Par virement** : possible (virement international SWIFT vers le compte au Cameroun), mais plus cher et plus
lent depuis l'Amérique du Nord. Utile pour les gros montants.

### Depuis l'Europe (France, Belgique, Suisse, Allemagne, Royaume-Uni…)

**Par carte ou PayPal** : comme ci-dessus, en **EUR**, **GBP** ou **CHF**. L'euro a une parité fixe avec le
franc CFA : l'équivalent affiché est exact (hors frais).

**Par virement bancaire**

1. Jean-Paul, à Lyon, choisit « Virement bancaire », 200 €. L'application crée le don « en attente » et lui
   affiche (et lui envoie par e-mail) : titulaire, banque, IBAN ou numéro de compte, BIC/SWIFT, montant et
   **la référence à recopier dans le motif**.
2. Il fait le virement depuis sa banque. Vers un compte au Cameroun, c'est un **virement international
   SWIFT** (ou SEPA si l'association dispose d'un compte en zone euro). Conseil affiché : choisir les frais
   **partagés (SHA)**.
3. Les fonds arrivent sur le compte bancaire de l'association en 1 à 5 jours ouvrés, convertis en XAF à la
   parité fixe si le compte est en francs CFA.
4. Le trésorier ouvre l'**Espace association → Virements à rapprocher**, retrouve la ligne grâce à la
   référence lue sur le relevé, saisit **le montant réellement reçu** (des frais ont pu être prélevés en
   route) et la référence de l'opération bancaire, puis confirme. Le don est comptabilisé pour le montant
   reçu, le reçu part, la ligne apparaît au registre.
5. Sans virement reçu après 21 jours (`BANK_TRANSFER_EXPIRY_DAYS`), le don passe « expiré ». Il reste
   confirmable si le virement arrive plus tard.

> **Et les services de transfert d'argent ?** (Western Union, WorldRemit, Wise…) Un donateur peut les
> utiliser **vers le compte bancaire de l'association**, avec la référence dans le motif : c'est alors un
> virement comme un autre. N'acceptez jamais d'envoi vers un numéro ou un compte personnel.

### Depuis le Cameroun et la zone CEMAC

**Par Orange Money ou MTN MoMo**

1. Christelle, à Douala, choisit « Cameroun », 10 000 FCFA, « Mobile Money ».
2. Elle est envoyée sur la page de l'agrégateur (CinetPay ou Flutterwave), choisit Orange Money ou MoMo,
   entre son numéro et **valide sur son téléphone avec son code secret** (que nous ne voyons jamais).
3. L'agrégateur confirme, l'application vérifie, comptabilise, envoie le reçu, ajoute la ligne au registre.
4. L'agrégateur reverse sur le compte bancaire de l'association.

**Par carte locale ou virement local** : mêmes parcours que plus haut, en XAF.

### Depuis l'Afrique de l'Ouest (Sénégal, Côte d'Ivoire…)

**Wave** ou **Mobile Money** en **XOF**, via Wave Business ou CinetPay. Le XOF et le XAF ont la même parité
avec l'euro : l'équivalent en XAF est exact.

### Partout dans le monde, en cryptomonnaie

Le don est libellé en USD ou EUR ; le donateur paie l'équivalent en Bitcoin, USDT, USDC ou Ethereum sur la
page de NOWPayments (ou de votre serveur BTCPay). Le don n'est compté qu'après confirmation sur la
blockchain (10 à 60 minutes). Un paiement partiel n'est jamais compté et part en contrôle. Les fonds vont
sur le portefeuille crypto de l'association, **pas sur le compte bancaire** (voir le cadre réglementaire).

### Ce qui se passe techniquement pour un paiement par carte

```mermaid
sequenceDiagram
  participant D as Donateur
  participant S as Site (Django)
  participant P as Prestataire
  participant B as Banque de l'association
  D->>S: Formulaire (pays, montant, moyen, e-mail)
  S->>S: Crée le don « en attente » + référence unique
  S->>P: Crée la session de paiement (montant, devise, référence)
  P-->>S: URL de paiement hébergée (domaine vérifié)
  S-->>D: Redirection vers la page du prestataire
  D->>P: Saisit sa carte, 3-D Secure
  P-->>S: Webhook signé « paiement réussi »
  S->>P: Relit le statut avec la clé secrète
  P-->>S: Statut, montant, devise
  S->>S: Vérifie montant + devise, passe « payé », écrit au grand livre
  S-->>D: Reçu par e-mail, ligne au registre public
  P->>B: Reversement (frais déduits), selon le contrat
```

---

## 6. Traçabilité : qui a donné quoi, et où est l'argent

Chaque don laisse une trace à cinq endroits, tous reliés par **la même référence** :

| Où | Ce qu'on y trouve | Qui le voit |
|---|---|---|
| **Reçu par e-mail** | Référence, montant exact, devise, moyen, cagnotte | Le donateur |
| **Registre public** de la cagnotte | Nom ou « Anonyme », pays, moyen, montant ou « montant masqué », message | Tout le monde |
| **Espace association** et **export CSV** | Tout : e-mail, pays, options, référence prestataire, statut | L'équipe |
| **Grand livre** (comptabilité en partie double) | Une écriture par don, par remboursement, par retrait. **Impossible à modifier ou supprimer** (triggers PostgreSQL) | L'équipe, via l'administration |
| **Journal d'audit** | Création du don, confirmations, virements confirmés (par qui, montant attendu / reçu, référence bancaire), exports, connexions | L'équipe, via l'administration |

Et chez les prestataires : le tableau de bord Flutterwave / CinetPay / PayPal affiche chaque paiement avec la
même référence (`tx_ref`, `transaction_id`, `invoice_id`…).

**Procédure de rapprochement conseillée (chaque mois)** :

1. Exportez le registre (CSV) depuis l'espace association.
2. Exportez les transactions de chaque prestataire et le relevé bancaire du mois.
3. Vérifiez : chaque don « payé » existe chez le prestataire avec la même référence ; chaque reversement
   reçu à la banque correspond à la somme des dons du prestataire moins ses frais ; chaque virement direct du
   relevé a été confirmé dans l'application.
4. Traitez les dons « à contrôler » (montant incohérent, crypto partielle) dans l'administration.
5. Archivez les trois fichiers : c'est votre justificatif pour l'assemblée générale et les membres.

La commande `reconcile_payments --check-ledger` vérifie en continu que le grand livre est équilibré ; une
anomalie est écrite dans le journal.

---

## 7. Démarrage en local et vrais paiements

### 7.1 Installer et lancer

Pré-requis : [uv](https://docs.astral.sh/uv/). Copiez `.env.example` en `.env` et remplissez au minimum
`DJANGO_SECRET_KEY`, `DJANGO_DEBUG=True`, `SITE_URL=http://127.0.0.1:8000` et `FIELD_ENCRYPTION_KEYS`
(`uv run python manage.py generate_encryption_key`).

```powershell
uv sync
```

```powershell
uv run python manage.py migrate
```

```powershell
uv run python manage.py update_exchange_rates
```

```powershell
uv run python manage.py init_cagnotte --titre "Cagnotte générale 2027" --objectif 5000000 --fin 2027-12-31
```

```powershell
uv run python manage.py createsuperuser
```

```powershell
uv run python manage.py runserver
```

Ouvrez http://127.0.0.1:8000. `init_cagnotte` crée la cagnotte générale (ou la met à jour), **sans aucun
don**. Les cagnottes de projet se créent depuis l'espace association. Les e-mails (reçus, instructions de
virement) s'affichent dans le terminal tant qu'aucun SMTP n'est configuré. Le compte de l'équipe active la
double authentification à sa première connexion (lien « Espace équipe » en bas de page).

Sans clé de prestataire, la carte « Contribuer » affiche « Les paiements ouvrent bientôt » : c'est normal.

### 7.2 Brancher Flutterwave en mode test (aucun dossier nécessaire)

Le mode test de Flutterwave utilise **la vraie page de paiement et la vraie API** ; seul l'argent n'est pas
débité. C'est exactement le parcours final : pour passer au réel, on change seulement la clé.

1. Créez le compte sur [flutterwave.com](https://flutterwave.com), au nom de l'association si possible. Le
   mode test est disponible tout de suite, sans validation du dossier.
2. Dans le tableau de bord, passez en **Test mode**, puis **Settings → API Keys** : copiez la **Secret Key**
   (elle commence par `FLWSECK_TEST-`). Si la page n'affiche qu'un *Client ID* et un *Client Secret*, c'est
   l'API v4 : voir la [section 0](#0-état-du-projet-à-lire-en-premier).
3. Dans `.env` :

   ```
   FLUTTERWAVE_SECRET_KEY=FLWSECK_TEST-...
   ```

   Ne commitez jamais `.env` (il est dans `.gitignore`) et n'envoyez jamais une clé par e-mail ou message.
4. Redémarrez le serveur. Le formulaire propose alors **Carte** (USD, EUR, GBP, XAF, XOF…) et **Mobile
   Money** (XAF, XOF…), et le bandeau « Recette » s'affiche en haut de toutes les pages.

### 7.3 Faire un paiement de test de bout en bout

1. Sur la cagnotte : pays, montant, « Carte bancaire », e-mail, puis « Contribuer ». Le site crée le don
   (statut « en attente », référence `CF…`) et redirige vers la page hébergée de Flutterwave.
2. Payez avec une **carte de test** ou un numéro Mobile Money de test, donnés sur la page officielle
   [Testing helpers](https://developer.flutterwave.com/v3.0/docs/testing). En mode test, le Mobile Money
   francophone se valide automatiquement après quelques secondes
   ([documentation](https://developer.flutterwave.com/v3.0/docs/francophone)).
3. Au retour sur le site, le serveur **relit lui-même** la transaction (`GET /v3/transactions/{id}/verify`)
   et vérifie la référence, le montant et la devise. Le don passe « payé », le reçu part (terminal), la ligne
   apparaît au registre et le compteur avance.
4. Si le donateur ferme la page avant le retour, `reconcile_payments` rattrape le paiement (toutes les
   5 minutes en production ; en local : `uv run python manage.py reconcile_payments`).

Tout cela fonctionne **sur `localhost`, sans adresse publique**, parce que la confirmation se fait au retour
du donateur et par la relecture périodique.

Les dons de test sont de vrais enregistrements dans la base locale. La base de production est distincte et
part de zéro.

### 7.4 Webhooks : il faut une adresse publique

Flutterwave notifie aussi chaque paiement sur `https://VOTRE_DOMAINE/webhooks/flutterwave/`, une adresse
qu'il ne peut pas joindre sur `localhost`. Le webhook n'est qu'un filet de sécurité (il déclenche la même
relecture côté serveur), mais il faut le tester avant l'ouverture :

- soit sur le serveur de production ([section 11](#11-déploiement-en-production)) ;
- soit avec un tunnel temporaire, par exemple `cloudflared tunnel --url http://127.0.0.1:8000`, puis mettre
  l'adresse fournie dans `SITE_URL`, `DJANGO_ALLOWED_HOSTS` et `DJANGO_CSRF_TRUSTED_ORIGINS`.

Dans **Settings → Webhooks** : l'URL ci-dessus et un *secret hash* de votre choix, recopié dans
`FLUTTERWAVE_WEBHOOK_HASH`. L'application compare l'en-tête `verif-hash` en temps constant et refuse
tout le reste.

### 7.5 Passer aux vrais paiements

1. Dossier de l'association et compte bancaire au nom de l'association ([section 4](#4-où-arrive-largent--les-comptes-à-ouvrir)).
2. Site en ligne sur son domaine, en HTTPS ([section 11](#11-déploiement-en-production)), avec les pages
   conditions, confidentialité et remboursement remplies : Flutterwave les vérifie.
3. Dans le tableau de bord : demande d'activation (*Go live*), compte de reversement = compte bancaire de
   l'association, reversement le plus fréquent possible.
4. Dans `.env.production` : la clé **live** (`FLWSECK-…`) et le secret hash, puis redémarrage. Le bandeau
   « Recette » disparaît de lui-même.
5. Premier vrai don de contrôle (par exemple 500 FCFA en Mobile Money et 1 € par carte) : vérifier le
   registre, le reçu, la même référence (`tx_ref`) dans le tableau de bord Flutterwave, puis le reversement
   sur le relevé bancaire.

### 7.6 Tests automatisés

```powershell
uv run pytest
```

171 tests couvrent notamment : signatures de webhooks falsifiées ou rejouées, montants et devises
incohérents, double comptabilisation, transitions d'état interdites, redirections ouvertes, fichiers
piégés, règle des quatre yeux, virement bancaire (instructions, e-mail, confirmation réservée à l'équipe
avec double authentification, montant réellement reçu, expiration), registre public (anonymat, montants
masqués, tri, filtre par pays), export CSV (accès, injection de formules), paiements crypto partiels, CSRF,
limitation de débit, en-têtes de sécurité, et **l'absence de simulation sur le site** (aucun moyen proposé
sans clé, bandeau de recette uniquement avec des clés de test, `init_cagnotte` sans don).

Les tests de parcours de don utilisent le fournisseur fictif `sandbox`, activé **uniquement** dans
`config/test_settings.py`.

---

## 8. Architecture technique

```
apps/
  core/        sécurité transverse, audit immuable, chiffrement, montants, pays et devises (geo.py),
               parcours de l'argent par région (flows.py)
  accounts/    comptes de l'équipe (connexion par e-mail, inscriptions publiques fermées)
  campaigns/   cagnottes, registre des contributions, espace association, export CSV
  payments/    dons, fournisseurs, webhooks, grand livre en partie double, retraits, virements,
               taux de change et convertisseur
    providers/ stripe · paypal · flutterwave · cinetpay · wave · nowpayments · btcpay · bank_transfer
               (+ sandbox : fournisseur fictif réservé aux tests automatisés)
templates/     gabarits (carte de la cagnotte, fiche « Contribuer », registre, parcours)
static/        app.css, app.js, logos des moyens de paiement (img/pay/)
```

### Le parcours d'un don

1. Le donateur choisit pays, montant, devise et moyen. Le serveur valide le montant (minimum, maximum,
   multiples de 5 pour le franc CFA) et choisit le fournisseur (`PAYMENTS["ROUTING"]`).
2. Le don est créé avec une référence imprévisible ; le fournisseur renvoie une URL de paiement. **Cette URL
   n'est suivie que si son domaine appartient au fournisseur.** Pour un virement, l'application affiche ses
   propres instructions.
3. Au retour ou à l'arrivée d'un webhook, **le statut est relu côté serveur** avec notre clé secrète. Ni
   l'URL de retour ni le contenu du webhook ne font foi.
4. Montant et devise confirmés doivent correspondre exactement, sinon le don est bloqué « à contrôler ».
5. Passage à « payé » sous verrou de ligne, écriture équilibrée au grand livre avec clé d'idempotence :
   **un don n'est jamais compté deux fois**.
6. `reconcile_payments` relit les dons en attente toutes les 5 minutes.

### Le parcours d'un retrait (règle des quatre yeux)

1. Un membre de l'équipe enregistre le retrait (double authentification obligatoire). Le montant ne peut pas
   dépasser le solde disponible. Les coordonnées (IBAN, numéro Mobile Money, adresse crypto) sont
   **chiffrées** (Fernet).
2. Un **autre membre** l'approuve dans l'administration.
3. Après le virement, une personne **différente de celle qui a approuvé** saisit la référence et confirme.

Tant qu'une seule personne gère l'association, `PAYOUT_FOUR_EYES=False` permet de tout faire seul ; le
journal d'audit l'indique. Réactivez la règle dès qu'un trésorier vous rejoint.

### Devises, taux de change et convertisseur

- Un don est **toujours débité dans la devise choisie**, au montant exact saisi. Les taux ne servent qu'à
  l'affichage (équivalent, progression, convertisseur), jamais à la comptabilité.
- `update_exchange_rates` refuse une réponse qui ne respecte pas la parité EUR/XAF (655,957) ou qui varie de
  plus de 50 % en un jour (sauf `--force`).
- Limites par don et montants suggérés : `apps/core/money.py`.

---

## 9. Sécurité

**Paiements**
- Aucune donnée de carte sur nos serveurs : pages hébergées par les fournisseurs (PCI DSS SAQ A).
- Statut vérifié côté serveur avec contrôle du montant et de la devise.
- Webhooks authentifiés (signatures HMAC, vérification par API), dédupliqués, limités en taille.
- Machine à états : un don payé ne redevient jamais « échoué ».
- Montants en entiers (unités mineures), jamais de flottants.
- Virements confirmés uniquement par l'équipe, avec double authentification, et tracés.

**Comptabilité**
- Grand livre en partie double, écritures et journal d'audit **immuables** (ORM + triggers PostgreSQL).

**Comptes**
- Argon2, double authentification obligatoire pour l'équipe, sessions de 8 h, cookies `__Host-`.

**Application web**
- CSP stricte : aucun script ni style en ligne, aucune ressource tierce (sauf Turnstile s'il est activé).
- HSTS, `X-Frame-Options: DENY`, `nosniff`, `Permissions-Policy`, COOP, CORP.
- Limitation de débit sur les dons, webhooks, retraits, confirmations de virement, exports, connexion.
- Export CSV protégé contre l'injection de formules.

**Production**
- Le démarrage échoue si la configuration est dangereuse (`SITE_URL` sans HTTPS, clé de chiffrement
  absente…).
- Conteneurs en lecture seule, sans privilèges, utilisateur non root.

---

## 10. Configurer les fournisseurs de paiement

| Moyen | Fournisseur(s) dans l'app, par ordre | Devises |
|---|---|---|
| Visa, Mastercard, Apple/Google Pay | Stripe → Flutterwave → CinetPay | Stripe : 37 devises ; Flutterwave : USD, EUR, GBP, XAF, XOF et devises africaines ; CinetPay : XAF, XOF, USD |
| PayPal | PayPal | 17 devises dont USD, CAD, EUR, GBP, CHF (pas XAF/XOF) |
| Orange Money, MTN MoMo, Moov | CinetPay → Flutterwave | XAF, XOF (+ CDF, GNF, GHS, KES, UGX, RWF, TZS, ZMW) |
| Wave | Wave Business → CinetPay | XAF ou XOF selon le compte |
| Virement bancaire | `bank_transfer` (sans intermédiaire) | Devises de `BANK_TRANSFER_ACCOUNTS` |
| Cryptomonnaies | NOWPayments → BTCPay Server | Facture en USD, EUR, GBP, CAD, CHF |

Un fournisseur n'est proposé que si ses clés sont configurées **et** qu'il accepte la devise : l'interface
n'affiche jamais un moyen indisponible. URL de webhook à déclarer chez chacun :
`https://VOTRE_DOMAINE/webhooks/<nom>/` (`stripe`, `paypal`, `flutterwave`, `cinetpay`, `wave`, `btcpay`).

### Dons en cryptomonnaies

- **NOWPayments** : plus de 300 actifs. La **clé IPN** (`NOWPAYMENTS_IPN_SECRET`) est obligatoire.
- **BTCPay Server** : libre, auto-hébergé, Bitcoin et Lightning. Clé d'API limitée à la boutique
  (`btcpay.store.cancreateinvoice`, `btcpay.store.canviewinvoices`) et webhook signé.

### Points à valider avec vos comptes réels

- **CinetPay** : l'ordre des champs du jeton HMAC `x-token` (vérification désactivée par défaut, ce qui reste
  sûr puisque le statut est relu par l'API).
- **Flutterwave** : l'acceptation des cartes étrangères et les délais de reversement en XAF pour un compte
  camerounais (licence obtenue en juin 2025 avec Ecobank : [fintech.global](https://fintech.global/2025/06/27/flutterwave-expands-licensed-payments-in-cameroon/)).
- **PayPal** : la possibilité de retirer les fonds d'un compte Business camerounais vers une banque locale.
- **Wave** : l'accès à l'API Checkout pour votre compte ([Écomatin](https://ecomatin.net/paiements-wave-debarque-au-cameroun-grace-a-un-deal-avec-cbc)).
- **NOWPayments** : l'environnement de test et les devises de facturation.

---

## 11. Déploiement en production

1. Un serveur (VPS) avec Docker et un nom de domaine qui pointe dessus.
2. Copiez `.env.example` en `.env.production` et remplissez-le : clé secrète, `SITE_URL` en https, clés de
   chiffrement (`uv run python manage.py generate_encryption_key`), SMTP, clés des fournisseurs,
   `BANK_TRANSFER_ACCOUNTS`, `ORGANIZATION_NAME`. Mettez `POSTGRES_PASSWORD` et `DOMAIN` dans
   l'environnement de Compose.
3. `docker compose up -d --build`, puis créez le premier compte de l'équipe.
4. Déclarez les URL de webhook chez chaque fournisseur ; réglez les reversements vers le compte bancaire.
5. Sauvegardez **à part** les clés `FIELD_ENCRYPTION_KEYS`.
6. Sauvegarde chiffrée quotidienne de PostgreSQL et du volume `media`.

---

## 12. Design

Direction « **la poche commune** », inspirée d'une maquette d'application d'épargne
([Fintech Smart Saving App UI, Alamin Hossen, Dribbble](https://dribbble.com/shots/27204533-Fintech-Smart-Saving-App-UI)),
sans en reprendre les écrans : la cagnotte se lit comme une poche d'épargne partagée.

- **Solde** : le total collecté en grand, en blanc sur un dégradé violet, « collectés sur 5 000 000 FCFA ».
- **Poche** : une carte translucide avec le pourcentage atteint, le montant qui manque, les jours restants et
  une barre de progression (élément `<progress>`, sans style en ligne à cause de la CSP).
- **Actions** : une tuile par moyen de paiement **réellement ouvert** ; un clic choisit ce moyen dans le
  formulaire (et la devise où il est disponible).
- **Carte « Contribuer »** : formulaire blanc très arrondi, montants suggérés en pilules, moyens de paiement
  avec leurs logos, bouton noir en pilule.
- **Projets** : liste de « poches » (une ligne par cagnotte de projet avec sa barre).
- **Registre** : présenté comme un relevé de compte (avatar, pays, moyen, montant).
- **Mobile** : barre de navigation flottante en bas de l'écran.

Le système (couleurs, composants, règles) est décrit dans [DESIGN.md](DESIGN.md).

- Logos des moyens de paiement : `static/img/pay/`. Visa, Mastercard, PayPal, Apple Pay, Google Pay,
  Bitcoin, Tether et Ethereum viennent de [Simple Icons](https://simpleicons.org/) (licence CC0) ;
  Orange Money, MTN MoMo et Wave sont des tuiles typographiques aux couleurs des marques, à remplacer par
  les logos officiels fournis par chaque opérateur une fois les contrats signés.
- Icônes : dessinées en SVG au même trait (`templates/includes/icon.html`).
- Polices : polices système (Segoe UI Variable sous Windows, police système ailleurs). Une police
  auto-hébergée dans `static/fonts/` peut être ajoutée plus tard.
- L'identité (nom, logo) est **provisoire** : changez le nom avec `ORGANIZATION_NAME` et le logo dans
  `templates/includes/logo.svg` et `static/img/favicon.svg`.

---

## 13. Cadre réglementaire (à faire valider par un juriste)

- **Zone CEMAC** : le règlement n°01/24/CEMAC/UMAC/COBAC du 20 décembre 2024 encadre le financement
  participatif **pour le compte de tiers**. Une association qui collecte pour ses propres projets relève
  plutôt du régime des associations et de l'appel à la générosité publique : faites confirmer ce point.
- Passer par des prestataires agréés évite de détenir vous-même les fonds, mais ne dispense pas des
  obligations de vérification d'identité et de lutte contre le blanchiment.
- **Cryptomonnaies** : en mai 2022, la COBAC a interdit aux banques et établissements assujettis de
  détenir, échanger ou convertir des crypto-actifs (vérifiez que la décision est toujours en vigueur). La
  conversion en francs CFA par les circuits bancaires locaux reste fermée : faites valider l'option crypto
  avant de l'activer.
- **Données personnelles** : loi camerounaise n°2024/017, RGPD pour les donateurs européens.
- Les pages « Confidentialité » et « Conditions » sont provisoires. Elles seront rédigées à partir des
  documents de l'association, et sont **exigées par les agrégateurs** pour ouvrir un compte marchand.

---

## 14. Pistes d'évolution

- Versements automatiques via les API de transfert (Flutterwave Transfers, MTN MoMo Disbursements).
- Import du relevé bancaire (CSV) pour rapprocher les virements automatiquement par la référence.
- Remboursements depuis l'administration, via les API des fournisseurs.
- Version anglaise (diaspora anglophone du Canada, des États-Unis et du Royaume-Uni).
- Reçus fiscaux pour les pays où les dons ouvrent droit à déduction.
