"""
Parcours de l'argent, du pays du donateur jusqu'au compte de l'association.

Contenu éditorial des pages « Comment donner » et de l'accueil. Chaque parcours a
quatre étapes, toujours les mêmes : ce que fait le donateur, qui encaisse, où
arrive l'argent, comment il est tracé. À tenir à jour quand un prestataire change.
"""

STEP_TITLES = ("Vous payez", "Le prestataire encaisse", "L'argent arrive", "C'est tracé")

ROUTES = {
    "card": {
        "label": "Carte bancaire",
        "logos": ["visa", "mastercard", "applepay", "googlepay"],
        "short": ('Par carte, sur la page sécurisée du prestataire', 'Le prestataire débite et nous confirme', "Reversé sur le compte bancaire de l'association", 'Inscrit au registre, reçu par e-mail'),
        "steps": (
            "Vous saisissez votre carte sur la page sécurisée du prestataire. Votre banque peut vous demander "
            "de confirmer (3-D Secure).",
            "Le prestataire de paiement débite votre carte dans votre devise et nous confirme le paiement.",
            "Il reverse les fonds, frais déduits, sur le compte bancaire de l'association au Cameroun, en francs CFA.",
            "Votre don entre dans le registre public dès sa confirmation. Le reçu part par e-mail avec sa référence.",
        ),
        "delay": "Confirmation immédiate",
        "note": "Votre banque peut facturer des frais de paiement à l'étranger.",
    },
    "paypal": {
        "label": "PayPal",
        "logos": ["paypal"],
        "short": ('Avec votre compte PayPal ou une carte', 'PayPal encaisse et nous confirme', 'Compte PayPal Business, puis compte bancaire', 'Inscrit au registre, reçu par e-mail'),
        "steps": (
            "Vous vous connectez à PayPal, ou vous payez par carte via PayPal sans créer de compte.",
            "PayPal encaisse en euro, dollar, livre ou dollar canadien et nous confirme le paiement.",
            "Les fonds arrivent sur le compte PayPal Business de l'association, puis sont virés vers son compte bancaire.",
            "Votre don entre dans le registre public dès sa confirmation. Le reçu part par e-mail avec sa référence.",
        ),
        "delay": "Confirmation immédiate",
        "note": "Pratique si vous avez déjà un compte PayPal : rien à saisir.",
    },
    "bank_transfer": {
        "label": "Virement bancaire",
        "logos": ["bank"],
        "short": ('Virement avec votre référence unique', 'De votre banque à la nôtre, sans intermédiaire', "Compte bancaire de l'association", 'Rapproché sur le relevé, puis inscrit au registre'),
        "steps": (
            "Vous recevez nos coordonnées bancaires et une référence unique, à recopier dans le motif du virement.",
            "Pas d'intermédiaire : votre banque envoie les fonds directement à la nôtre.",
            "L'argent arrive sur le compte bancaire de l'association affiché sur notre site, et uniquement celui-là.",
            "L'équipe retrouve votre virement sur le relevé grâce à la référence, le confirme, et il entre dans le registre.",
        ),
        "delay": "1 à 5 jours ouvrés",
        "note": "Adapté aux gros montants. Frais d'envoi fixés par votre banque : choisissez les frais partagés (SHA).",
    },
    "mobile_money": {
        "label": "Mobile Money",
        "logos": ["orange-money", "mtn-momo"],
        "short": ('Validez sur votre téléphone', "L'agrégateur encaisse et nous confirme", "Reversé sur le compte bancaire de l'association", 'Inscrit au registre, reçu par e-mail'),
        "steps": (
            "Vous choisissez Orange Money ou MTN MoMo et validez sur votre téléphone avec votre code secret.",
            "Notre agrégateur de paiement encaisse auprès de l'opérateur et nous confirme le paiement.",
            "Il reverse les fonds sur le compte bancaire de l'association : vous ne payez jamais sur un numéro personnel.",
            "Votre don entre dans le registre public dès sa confirmation. Le reçu part par e-mail avec sa référence.",
        ),
        "delay": "Confirmation immédiate",
        "note": "Votre code secret reste sur votre téléphone : nous ne le voyons jamais.",
    },
    "wave": {
        "label": "Wave",
        "logos": ["wave"],
        "short": ("Validez dans l'application Wave", 'Wave encaisse et nous confirme', 'Compte Wave Business, puis compte bancaire', 'Inscrit au registre, reçu par e-mail'),
        "steps": (
            "Vous ouvrez le lien de paiement Wave et validez dans l'application.",
            "Wave encaisse et nous confirme le paiement.",
            "Les fonds arrivent sur le compte Wave Business de l'association, puis sont virés vers son compte bancaire.",
            "Votre don entre dans le registre public dès sa confirmation. Le reçu part par e-mail avec sa référence.",
        ),
        "delay": "Confirmation immédiate",
        "note": "Disponible selon les pays couverts par Wave Business.",
    },
    "crypto": {
        "label": "Cryptomonnaies",
        "logos": ["bitcoin", "tether", "ethereum"],
        "short": ('Depuis votre portefeuille crypto', 'Confirmé sur la blockchain', "Portefeuille crypto de l'association", 'Inscrit au registre après confirmation'),
        "steps": (
            "Vous payez en Bitcoin, USDT, USDC ou Ethereum depuis votre portefeuille, à l'adresse affichée.",
            "Le prestataire attend les confirmations de la blockchain avant de valider.",
            "Les fonds arrivent sur le portefeuille crypto de l'association, jamais sur un compte bancaire (règles CEMAC).",
            "Votre don entre dans le registre public après confirmation sur la blockchain.",
        ),
        "delay": "10 à 60 minutes",
        "note": "Un paiement partiel est signalé à l'équipe et vérifié à la main.",
    },
}

REGIONS = [
    {
        "code": "amerique",
        "name": "Amérique du Nord",
        "connectors": ["CA", "US"],
        "currencies": ["CAD", "USD"],
        "routes": ["card", "paypal", "bank_transfer", "crypto"],
        "advice": "Le plus simple depuis le Canada ou les États-Unis : carte bancaire ou PayPal, en dollars. "
                  "Pour un gros montant, un virement international (SWIFT) coûte moins cher en proportion.",
    },
    {
        "code": "europe",
        "name": "Europe",
        "connectors": ["FR", "BE", "DE", "CH", "GB"],
        "currencies": ["EUR", "GBP", "CHF"],
        "routes": ["card", "paypal", "bank_transfer", "crypto"],
        "advice": "Depuis la France, la Belgique, la Suisse ou le Royaume-Uni : carte ou PayPal en euros ou en livres. "
                  "L'euro a une parité fixe avec le franc CFA (1 € = 655,957 FCFA) : pas de surprise de change.",
    },
    {
        "code": "cemac",
        "name": "Afrique centrale",
        "connectors": ["CM", "GA", "CG", "TD"],
        "currencies": ["XAF"],
        "routes": ["mobile_money", "wave", "card", "bank_transfer"],
        "advice": "Au Cameroun et en zone CEMAC : Orange Money ou MTN MoMo, en francs CFA, validé en quelques secondes "
                  "sur votre téléphone.",
    },
    {
        "code": "uemoa",
        "name": "Afrique de l'Ouest",
        "connectors": ["SN", "CI", "BF", "ML"],
        "currencies": ["XOF"],
        "routes": ["wave", "mobile_money", "card"],
        "advice": "Au Sénégal, en Côte d'Ivoire et en zone UEMOA : Wave ou Mobile Money, en francs CFA de l'Ouest.",
    },
    {
        "code": "monde",
        "name": "Ailleurs dans le monde",
        "connectors": ["AE", "CN", "BR"],
        "currencies": ["USD", "EUR"],
        "routes": ["card", "paypal", "crypto", "bank_transfer"],
        "advice": "Partout ailleurs : carte bancaire, PayPal ou cryptomonnaies, en dollars ou en euros.",
    },
]

REGION_OF_COUNTRY = {c: r["code"] for r in REGIONS for c in r["connectors"]}


def region_for_country(country: str) -> str:
    from .geo import COUNTRY_GROUPS

    country = (country or "").upper()
    if country in REGION_OF_COUNTRY:
        return REGION_OF_COUNTRY[country]
    group = next((g for g, codes in COUNTRY_GROUPS if country in codes), "")
    return {
        "Amérique du Nord": "amerique",
        "Europe": "europe",
        "Afrique centrale": "cemac",
        "Afrique de l'Ouest": "uemoa",
    }.get(group, "monde")


def regions_with_routes(available: set[str] | None = None) -> list[dict]:
    """Régions et parcours prêts pour les gabarits ; `available` masque les moyens non branchés."""
    out = []
    for region in REGIONS:
        codes = [c for c in region["routes"] if available is None or c in available]
        out.append({
            **region,
            "route_list": [
                {"code": c, **ROUTES[c], "steps": list(zip(STEP_TITLES, ROUTES[c]["steps"]))} for c in codes
            ],
        })
    return out
