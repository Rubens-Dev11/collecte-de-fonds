# Collecte — la collecte de fonds de votre association

Site de dons d'**une seule association**, qui finance ses projets technologiques grâce à la diaspora
(Canada, États-Unis, Europe) et au public africain. Moyens de paiement : **cartes Visa / Mastercard /
Amex, Apple Pay, Google Pay, PayPal, Orange Money, MTN MoMo, Moov, Airtel, M-Pesa, Wave et
cryptomonnaies (Bitcoin, USDT, USDC, Ethereum…)**.

- Les donateurs n'ont **pas besoin de compte** : ils choisissent un projet (ou « Soutenir l'association »),
  un montant, leur devise et leur moyen de paiement.
- **41 devises de paiement** ; la devise du pays du donateur est présélectionnée (dollar canadien au Canada,
  euro en France…). Le formulaire affiche l'équivalent en francs CFA.
- **Convertisseur** public couvrant toutes les devises du monde (environ 160), taux mis à jour chaque jour.
- Seule l'**équipe de l'association** a un compte : elle crée et publie les projets, suit les dons et
  enregistre les retraits dans l'**espace association**.

---

## Stack retenue et pourquoi

| Couche | Choix | Raison |
|---|---|---|
| Langage | **Python 3.12** | Votre préférence, et un très bon écosystème pour la finance |
| Framework | **Django 5.2 LTS** | Sécurité par défaut (CSRF, ORM anti-injection, échappement XSS), admin intégré qui sert de back-office, support long terme jusqu'en 2028 |
| Auth | **django-allauth 65** | Comptes de l'équipe uniquement (inscriptions publiques fermées), e-mail vérifié, limitation des tentatives, **double authentification** (TOTP, codes de secours, clés de sécurité / passkeys) |
| Base | **PostgreSQL 17** | Transactions et verrous fiables (`SELECT … FOR UPDATE`), triggers d'immuabilité |
| Cache | **Redis** | Limitation de débit partagée entre processus |
| Interface | Gabarits Django + CSS/JS maison | Une seule base de code, **zéro script tiers**, CSP stricte |
| Déploiement | Docker Compose + **Caddy** | HTTPS automatique (Let's Encrypt), conteneurs en lecture seule |

Pourquoi pas FastAPI ou un front séparé (Next.js) ? Pour une application qui manipule de l'argent, chaque
composant en plus élargit la surface d'attaque. Django fournit en standard ce qu'il faudrait sinon
assembler et sécuriser à la main : sessions, CSRF, admin, migrations, permissions. Si vous voulez plus tard une
application mobile, il suffira d'ajouter une API (Django REST Framework) à côté de l'existant.

---

## Démarrage en local

Pré-requis : [uv](https://docs.astral.sh/uv/) (déjà installé sur cette machine).

```powershell
uv sync
```

```powershell
uv run python manage.py migrate
```

```powershell
uv run python manage.py seed_demo
```

```powershell
uv run python manage.py update_exchange_rates
```

```powershell
uv run python manage.py createsuperuser
```

```powershell
uv run python manage.py runserver
```

Ouvrez http://127.0.0.1:8000. Le fichier `.env` de développement active le **bac à sable** : un faux
fournisseur de paiement qui permet de tester tout le parcours (succès, refus, annulation, et même un
« montant falsifié » pour vérifier que la fraude est détectée). Les e-mails (vérification de compte, reçus)
s'affichent dans le terminal.

Le compte administrateur doit activer la double authentification à sa première connexion : c'est obligatoire
pour l'équipe. On se connecte par le lien « Espace équipe » en bas de page ; les autres membres de l'équipe
sont créés depuis l'administration (Utilisateurs → ajouter, cocher « Statut équipe »).

### Tests

```powershell
uv run pytest
```

150 tests couvrent notamment : signatures de webhooks falsifiées ou rejouées, montants et devises
incohérents, double comptabilisation, transitions d'état interdites, redirections ouvertes, fichiers
piégés, règle des quatre yeux sur les retraits, accès réservé à l'équipe, source de taux de change
douteuse, devise suggérée selon le pays, paiements crypto partiels ou d'une autre boutique, CSRF,
limitation de débit, en-têtes de sécurité.

---

## Architecture

```
apps/
  core/        sécurité transverse : audit immuable, chiffrement, montants, IP client, en-têtes, contrôles
  accounts/    comptes de l'équipe (connexion par e-mail, inscriptions publiques fermées)
  campaigns/   projets de l'association, publication, espace association
  payments/    dons, fournisseurs, webhooks, grand livre en partie double, retraits,
               taux de change et convertisseur
    providers/ stripe · paypal · flutterwave · cinetpay · wave · nowpayments · btcpay · sandbox
```

### Le parcours d'un don

1. Le donateur choisit montant, devise et moyen de paiement. Le serveur valide le montant (minimum,
   maximum, multiples de 5 pour le franc CFA) et choisit le fournisseur (`PAYMENTS["ROUTING"]`).
2. Le don est créé avec une référence imprévisible, puis le fournisseur renvoie une URL de paiement.
   **Cette URL n'est suivie que si son domaine appartient au fournisseur** (aucune redirection ouverte).
3. Le donateur paie sur la page hébergée du fournisseur. Nous ne voyons jamais la carte ni le code PIN.
4. Au retour, ou quand un webhook arrive, **le statut est relu côté serveur** auprès de l'API du
   fournisseur avec notre clé secrète. Ni les paramètres de l'URL de retour, ni le contenu du webhook ne font
   foi.
5. Le montant et la devise confirmés doivent correspondre exactement. Sinon le don est bloqué et marqué
   « à contrôler », avec une alerte critique dans le journal d'audit.
6. Le don passe à « payé » sous verrou de ligne. Une écriture équilibrée est passée dans le grand livre
   avec une clé d'idempotence unique : **un don n'est jamais compté deux fois**, même si dix webhooks
   arrivent en même temps.
7. La commande `reconcile_payments`, lancée toutes les 5 minutes, relit les dons en attente au cas où un
   webhook se serait perdu.

### Le parcours d'un retrait (règle des quatre yeux)

Les fonds restent chez les prestataires (CinetPay, Flutterwave…) jusqu'à ce que l'association les vire sur
ses propres comptes. Chaque retrait est enregistré dans l'application pour garder des soldes exacts :

1. Un membre de l'équipe enregistre le retrait depuis l'espace association (double authentification
   obligatoire). Le montant ne peut pas dépasser le solde disponible, déduction faite des retraits en cours.
   Les coordonnées (numéro Mobile Money, IBAN…) sont **chiffrées** (Fernet, rotation des clés possible).
2. Un **autre membre** l'**approuve** dans l'administration.
3. Après le virement chez le prestataire, une personne **différente de celle qui a approuvé** saisit la
   référence et confirme. L'écriture comptable est alors passée.

Chaque consultation des coordonnées déchiffrées est tracée. Tant qu'une seule personne gère l'association,
`PAYOUT_FOUR_EYES=False` permet de tout faire seul ; chaque étape reste tracée, et le journal d'audit indique
que la règle était désactivée. Réactivez-la dès qu'un trésorier vous rejoint.

### Devises, taux de change et convertisseur

- Un don est **toujours débité dans la devise choisie par le donateur**, au montant exact qu'il a saisi. Les
  taux de change ne servent qu'à l'affichage : convertisseur, équivalent en francs CFA sous le montant,
  progression des projets qui reçoivent des dons en plusieurs devises. Ils n'entrent jamais dans la comptabilité.
- La commande `update_exchange_rates` (lancée chaque jour par le service `rates` de Docker Compose) récupère
  les taux auprès d'ExchangeRate-API. La réponse est refusée si la parité fixe EUR/XAF (655,957) n'est pas
  respectée. Une variation de plus de 50 % en un jour est également refusée, sauf avec `--force`. Les parités
  fixes du franc CFA ne sont jamais écrasées.
- La devise présélectionnée vient du pays du donateur : en-tête `CF-IPCountry` si le site est derrière
  Cloudflare, sinon la langue du navigateur (fr-CA → CAD, en-US → USD, fr-FR → EUR). Si cette devise n'est pas
  payable, une devise proche est proposée (EUR en Europe, USD ailleurs, franc CFA en Afrique).
- Les limites par don et les montants suggérés de chaque devise sont dans `apps/core/money.py`. Une devise de
  paiement de plus = une ligne, plus son ajout dans la liste du prestataire concerné.

---

## Mesures de sécurité

**Paiements**
- Aucune donnée de carte sur nos serveurs : pages hébergées par les fournisseurs (périmètre PCI DSS minimal, SAQ A).
- Le statut est toujours vérifié côté serveur, avec contrôle du montant et de la devise.
- Webhooks authentifiés (Stripe : signature HMAC ; PayPal : vérification par l'API PayPal ; Wave : HMAC-SHA256
  avec fenêtre anti-rejeu de 5 minutes ; Flutterwave : secret hash comparé en temps constant ; CinetPay :
  HMAC optionnel), dédupliqués et limités en taille.
- Machine à états : un don payé ne redevient jamais « échoué », seul le remboursement est possible.
- Montants en entiers, en unités mineures. Aucun nombre flottant.
- Création et capture idempotentes chez les fournisseurs (`Idempotency-Key`, `PayPal-Request-Id`).

**Comptabilité**
- Grand livre en partie double, chaque écriture équilibrée par devise.
- Écritures et journal d'audit **immuables** : refus au niveau de l'ORM et **triggers PostgreSQL** qui
  interdisent `UPDATE` et `DELETE`.
- `reconcile_payments --check-ledger` vérifie l'équilibre global en continu.

**Comptes**
- Argon2 pour les mots de passe (12 caractères minimum, liste des mots de passe courants refusée).
- Double authentification obligatoire pour l'équipe ; la connexion à l'admin passe forcément par allauth.
- E-mail vérifié obligatoire, anti-énumération des comptes, champ piège contre les robots.
- Sessions de 8 h maximum, cookies `__Host-`, `Secure`, `HttpOnly`, `SameSite=Lax`.

**Application web**
- CSP stricte : aucun script ni style en ligne, aucune ressource tierce (sauf Turnstile s'il est activé),
  `frame-ancestors 'none'`.
- HSTS 1 an, redirection HTTPS, `X-Frame-Options: DENY`, `nosniff`, `Permissions-Policy`, COOP, CORP.
- Limitation de débit : dons (8/min et 40/h par IP), webhooks, retraits, création de projets, connexion.
- CAPTCHA Cloudflare Turnstile en option, contre le « card testing ».
- Pages connectées jamais mises en cache (`Cache-Control: no-store`).
- IP client lue correctement derrière un proxy (entrée de droite de `X-Forwarded-For`).
- URLs de retour et de webhook construites depuis `SITE_URL`, jamais depuis l'en-tête `Host`.

**Fichiers**
- Vérification des « magic bytes » et décodage réel des images ; protection contre les bombes de
  décompression.
- Images publiques ré-encodées en JPEG : métadonnées EXIF et GPS supprimées, contenus piégés neutralisés.

**Production**
- Le démarrage échoue si la configuration est dangereuse : bac à sable actif, `SITE_URL` sans HTTPS, clé de
  chiffrement absente.
- Conteneurs en lecture seule, sans privilèges (`cap_drop: ALL`, `no-new-privileges`), utilisateur non root.
- `security.txt` et `robots.txt` fournis, URL de l'admin personnalisable.

---

## Fournisseurs de paiement : quoi ouvrir, selon votre pays

| Moyen | Fournisseur(s) dans l'app | Devises | Remarques |
|---|---|---|---|
| Visa, Mastercard, Amex, Apple/Google Pay | **Stripe** → Flutterwave → CinetPay | Stripe : 37 devises (CAD, USD, EUR, GBP, CHF, XAF…) ; Flutterwave : USD, EUR, GBP, XAF, XOF et devises africaines ; CinetPay : XAF, XOF, USD | Stripe exige une entité dans un pays pris en charge (pas le Cameroun ni le Sénégal) et plafonne un paiement à 8 chiffres : au-delà, le don passe par le prestataire suivant |
| PayPal | **PayPal** | 17 devises dont USD, CAD, EUR, GBP, CHF | PayPal ne prend pas en charge XAF/XOF. La réception sur un compte camerounais reste incertaine : à confirmer auprès de PayPal |
| Orange Money, MTN MoMo, Moov | **CinetPay** → Flutterwave | XAF, XOF (+ CDF, GNF, GHS, KES, UGX, RWF, TZS, ZMW) | Les deux couvrent le Cameroun ; Flutterwave couvre aussi le Ghana, l'Afrique de l'Est et M-Pesa |
| Wave | **Wave Business** → CinetPay | devise de votre compte (`WAVE_CURRENCIES`) : XAF au Cameroun, XOF ailleurs | Au Cameroun, Wave opère via la CBC : API marchande à négocier directement |
| Cryptomonnaies | **NOWPayments** → BTCPay Server | facture en USD, EUR, GBP, CAD, CHF (`NOWPAYMENTS_CURRENCIES`, `BTCPAY_CURRENCIES`) ; le donateur paie en crypto | Voir la section ci-dessous |

**Pour la diaspora au Canada, aux États-Unis et en Europe**, la carte bancaire est le moyen le plus simple :
sans entité à l'étranger (donc sans Stripe), Flutterwave ou CinetPay encaissent les cartes internationales en
USD, EUR ou XAF. La banque du donateur convertit alors depuis sa devise. Le formulaire bascule
automatiquement sur la devise payable la plus proche.

L'ordre de préférence se règle dans `config/settings.py` (`PAYMENTS["ROUTING"]`). Un fournisseur n'est
proposé que si ses clés sont configurées **et** qu'il accepte la devise choisie. L'interface n'affiche donc
jamais un moyen de paiement indisponible.

**Configuration minimale conseillée pour démarrer depuis le Cameroun** : CinetPay (Mobile Money + cartes en
XAF/XOF) et Flutterwave (cartes internationales + Mobile Money). Ajoutez Stripe et PayPal si vous disposez
d'une entité à l'étranger (France, États-Unis…) pour la diaspora.

Pour chaque fournisseur, déclarez l'URL de webhook : `https://VOTRE_DOMAINE/webhooks/<nom>/`
(`stripe`, `paypal`, `flutterwave`, `cinetpay`, `wave`, `btcpay`). NOWPayments reçoit cette URL
automatiquement à chaque facture.

### Dons en cryptomonnaies

Le montant du don est toujours fixé dans une devise classique (dollar, euro…). Le donateur paie
l'équivalent en crypto au cours du moment, sur la page du prestataire. La comptabilité reste donc dans la
devise du don.

- **NOWPayments** (conseillé pour démarrer) : Bitcoin, USDT, USDC, Ethereum et plus de 300 actifs, environ
  0,5 % de frais. Les fonds sont envoyés vers le portefeuille de l'association. Créez la clé d'API et la
  **clé IPN** (`NOWPAYMENTS_IPN_SECRET`), qui est obligatoire : NOWPayments ne renvoie aucun identifiant au
  retour du donateur, la confirmation arrive uniquement par la notification signée.
- **BTCPay Server** : logiciel libre, auto-hébergé (ou chez un hébergeur BTCPay). Bitcoin et Lightning,
  sans intermédiaire ni commission. Créez une clé d'API limitée à votre boutique, avec les permissions
  `btcpay.store.cancreateinvoice` et `btcpay.store.canviewinvoices`, et un webhook signé.

Sécurité : la notification (signature HMAC-SHA512 chez NOWPayments, HMAC-SHA256 chez BTCPay) ne fait que
déclencher la relecture du paiement avec la clé d'API. Le paiement doit porter la référence du don et son prix
exact, et chez BTCPay appartenir à votre boutique. Un don n'est compté qu'une fois la transaction terminée
sur la blockchain. Un paiement partiel, en retard, en trop ou marqué payé à la main est **signalé à
l'équipe** (« à contrôler ») et un paiement partiel n'est jamais compté. Les retraits depuis un portefeuille
crypto s'enregistrent comme les autres (« Portefeuille crypto »).

### Points à valider avec vos comptes réels

Les intégrations suivent les documentations officielles. Trois points n'ont pas pu être confirmés en ligne
(documentation inaccessible ou incomplète) et sont à vérifier en mode test chez le fournisseur :

- **CinetPay** : l'ordre des champs du jeton HMAC `x-token`. La vérification est désactivée par défaut
  (`CINETPAY_VERIFY_HMAC=False`), ce qui reste sûr : la notification ne fait que déclencher la relecture du
  statut via `/v2/payment/check`. Activez-la une fois testée sur une vraie notification.
- **Flutterwave** : l'endpoint `verify_by_reference` (utilisé seulement si l'identifiant de transaction est
  inconnu) et les valeurs `payment_options` du Mobile Money francophone.
- **Wave** : la disponibilité de l'API Checkout pour votre pays et votre compte.
- **NOWPayments** : l'adresse de leur environnement de test (`NOWPAYMENTS_API_URL`) et la liste exacte des
  devises acceptées pour libeller une facture. La signature IPN suit leur documentation (corps JSON trié par
  clés, HMAC-SHA512) : à confirmer sur une vraie notification de test.

---

## Déploiement en production

1. Un serveur (VPS) avec Docker, et un nom de domaine qui pointe dessus.
2. Copiez `.env.example` en `.env.production` et remplissez-le : clé secrète, `SITE_URL` en https, clés de
   chiffrement (`uv run python manage.py generate_encryption_key`), e-mail SMTP, clés des fournisseurs.
   Mettez `POSTGRES_PASSWORD` et `DOMAIN` dans l'environnement ou dans un fichier `.env` lu par Compose.
3. Lancez :

```powershell
docker compose up -d --build
```

```powershell
docker compose exec web python manage.py createsuperuser
```

4. Déclarez les URL de webhook chez chaque fournisseur.
5. Sauvegardez **à part** les clés `FIELD_ENCRYPTION_KEYS` : sans elles, les coordonnées bancaires
   chiffrées deviennent illisibles.
6. Mettez en place une sauvegarde chiffrée et quotidienne de PostgreSQL et du volume `media`.

Compose démarre aussi deux services d'arrière-plan : `reconcile` (relit les paiements en attente toutes les
5 minutes) et `rates` (met à jour les taux de change une fois par jour).

---

## Cadre réglementaire (à faire valider par un juriste)

- **Zone CEMAC (Cameroun…)** : le règlement n°01/24/CEMAC/UMAC/COBAC du 20 décembre 2024 encadre le
  financement participatif **pour le compte de tiers** (agrément COSUMAF). Une association qui collecte des dons
  pour ses propres projets relève plutôt du régime des associations et de l'appel public à la générosité :
  faites confirmer ce point avec vos statuts.
- Passer par des **prestataires de paiement agréés** (CinetPay, Flutterwave, Stripe, PayPal…) évite de
  détenir vous-même les fonds, mais ne dispense pas des obligations de vérification d'identité (KYC) et de
  lutte contre le blanchiment (LBC/FT).
- **Cryptomonnaies en zone CEMAC** : en mai 2022, la COBAC a interdit aux banques et établissements
  assujettis de détenir, échanger ou convertir des cryptomonnaies (décision de 2022 : vérifiez qu'elle est
  toujours en vigueur). Une association n'est pas une banque, mais
  la conversion des cryptos en francs CFA par les circuits bancaires locaux reste fermée. Faites valider
  l'option crypto par un juriste avant de l'activer, et prévoyez de garder ou convertir les fonds hors zone
  CEMAC (NOWPayments peut verser les fonds dans une autre crypto que celle du donateur, par exemple un
  stablecoin).
- Données personnelles : loi camerounaise n°2024/017 sur la protection des données, RGPD si vous visez des
  donateurs européens.
- Les pages « Confidentialité » et « Conditions » sont provisoires : les conditions générales seront rédigées à
  partir des documents de l'association.

---

## Pistes d'évolution

- Versements automatiques via les API de transfert (Flutterwave Transfers, MTN MoMo Disbursements).
- Remboursements depuis l'admin, via les API des fournisseurs.
- File de tâches (Celery) pour les envois d'e-mails et la réconciliation à fort volume.
- Version anglaise de l'interface (le code est prêt pour l'internationalisation).
- Reçus fiscaux pour les donateurs de pays où les dons à une association ouvrent droit à déduction.
