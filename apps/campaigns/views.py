from allauth.mfa.utils import is_mfa_enabled
from django.conf import settings
from django.contrib import messages
from django.core.paginator import Paginator
from django.db.models import Q
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.utils.cache import patch_vary_headers
from django.views.decorators.http import require_POST
from django_ratelimit.decorators import ratelimit

from apps.core.audit import log_event
from apps.core.money import CURRENCIES
from apps.core.permissions import team_required

from .forms import CampaignForm
from .models import Campaign


def featured_campaign() -> Campaign | None:
    """Projet mis en avant (cible du bouton « Faire un don »), sinon le plus récent en ligne."""
    return Campaign.objects.filter(status=Campaign.Status.ACTIVE).order_by("-is_featured", "-published_at").first()


def home(request):
    from apps.core.flows import region_for_country, regions_with_routes
    from apps.core.geo import guess_country
    from apps.core.views import available_route_codes
    from apps.payments.converter import converter_context

    featured = featured_campaign()
    projects = list(Campaign.objects.filter(status=Campaign.Status.ACTIVE).exclude(pk=getattr(featured, "pk", None))[:6])
    context = detail_context(request, featured) if featured else {}
    routes = available_route_codes()
    context.update({
        "projects": projects,
        "featured": featured,
        "converter": converter_context(request),
        "crypto_available": "crypto" in routes,
        "regions": regions_with_routes(routes),
        "current_region": region_for_country(guess_country(request)),
    })
    response = render(request, "core/home.html", context)
    patch_vary_headers(response, ["Accept-Language"])
    return response


def donate_shortcut(request):
    """« Faire un don » : le projet mis en avant, ou la liste des projets."""
    project = featured_campaign()
    return redirect(project.get_absolute_url() + "#don-titre" if project else "campaign_list")


def campaign_list(request):
    qs = Campaign.objects.filter(status=Campaign.Status.ACTIVE).order_by("-is_featured", "-published_at")
    q = request.GET.get("q", "").strip()[:80]
    category = request.GET.get("categorie", "")
    if q:
        qs = qs.filter(Q(title__icontains=q) | Q(summary__icontains=q))
    if category in Campaign.Category.values:
        qs = qs.filter(category=category)
    page = Paginator(qs, 12).get_page(request.GET.get("page"))
    return render(
        request,
        "campaigns/list.html",
        {"page": page, "q": q, "category": category, "categories": Campaign.Category.choices},
    )


def _visible_campaign(request, slug) -> Campaign:
    campaign = get_object_or_404(Campaign, slug=slug)
    if not campaign.is_public and not request.user.is_staff:
        raise Http404
    return campaign


CONTRIBUTORS_SHOWN = 30


def contributors(campaign: Campaign, *, sort: str = "recent", country: str = "") -> dict:
    """Liste publique « qui a mis quoi », dans le respect de l'anonymat et des montants masqués."""
    from apps.core.geo import country_name, flag
    from apps.payments.rates import convert

    qs = campaign.donations.filter(status="succeeded")
    countries = sorted({c for c in qs.values_list("donor_country", flat=True) if c})
    if country:
        qs = qs.filter(donor_country=country)
    rows = []
    for d in qs.order_by("-paid_at")[:500]:
        try:
            weight = convert(d.amount_minor, d.currency, campaign.currency)
        except Exception:  # taux manquant : classé en dernier, jamais d'erreur à l'affichage
            weight = 0
        rows.append({
            "name": d.public_name,
            "initial": (d.public_name or "?")[:1].upper(),
            "country": d.donor_country,
            "country_name": country_name(d.donor_country),
            "flag": flag(d.donor_country),
            "amount_minor": None if d.hide_amount else d.amount_minor,
            "currency": d.currency,
            "message": d.message,
            "in_honor_of": d.in_honor_of,
            "method": d.get_method_display(),
            "paid_at": d.paid_at,
            "weight": weight,
        })
    if sort == "montant":
        rows.sort(key=lambda r: (r["amount_minor"] is not None, r["weight"]), reverse=True)
    return {
        "rows": rows[:CONTRIBUTORS_SHOWN],
        "total": len(rows),
        "countries": [{"code": c, "name": country_name(c), "flag": flag(c)} for c in countries],
        "sort": sort,
        "country": country,
    }


def detail_context(request, campaign: Campaign, form=None) -> dict:
    from django.conf import settings
    from django.utils import timezone

    from apps.core.geo import COUNTRY_NAMES, currency_for_country
    from apps.payments.forms import DonationForm
    from apps.payments.rates import rate_table
    from apps.payments.routing import METHODS, methods_by_currency

    form = form or DonationForm(campaign=campaign, request=request)
    by_currency = methods_by_currency()
    payable = [code for code, methods in by_currency.items() if methods]
    table = rate_table()
    rates = {code: str(table[code]) for code in set(payable) | {campaign.currency} if code in table}
    sort = "montant" if request.GET.get("tri") == "montant" else "recent"
    country = request.GET.get("pays", "").upper()[:2]
    people = contributors(campaign, sort=sort, country=country if country in COUNTRY_NAMES else "")
    from apps.core.flows import REGIONS, ROUTES, STEP_TITLES, region_for_country, regions_with_routes

    days_left = None
    if campaign.ends_at:
        days_left = max(0, (campaign.ends_at - timezone.now()).days)
    progress = campaign.progress()
    initial_country = form["donor_country"].value() or ""
    user = request.user
    return {
        "campaign": campaign,
        "form": form,
        "progress": progress,
        "remaining_minor": max(0, campaign.goal_minor - progress["total_minor"]),
        "board_regions": REGIONS,
        "current_region": region_for_country(initial_country),
        "journey_steps": list(zip(STEP_TITLES, ROUTES["card"]["short"])),
        "donors_count": campaign.donors_count(),
        "contributors": people,
        "countries_count": len(people["countries"]),
        "days_left": days_left,
        "share_url": settings.SITE_URL + campaign.get_absolute_url(),
        "methods": METHODS,
        # Seuls les moyens réellement branchés (clés configurées) sont montrés : aucun moyen fictif.
        "open_methods": {code: meta for code, meta in METHODS.items() if any(code in m for m in by_currency.values())},
        "payments_open": bool(payable),
        "donation_config": {
            "methods": by_currency,
            "presets": {code: list(CURRENCIES[code].suggested) for code in payable},
            "rates": rates,
            "reference": campaign.currency,
            # « Vous donnez depuis » : devise proposée pour chaque pays.
            "countryCurrency": {c: currency_for_country(c, payable, campaign.currency) for c in COUNTRY_NAMES},
            "countryRegion": {c: region_for_country(c) for c in COUNTRY_NAMES},
            "countryNames": COUNTRY_NAMES,
            "routes": {code: {"label": r["label"], "steps": list(r["short"]), "delay": r["delay"]} for code, r in ROUTES.items()},
            "stepTitles": list(STEP_TITLES),
        },
        "can_manage": user.is_staff and user.has_perm("campaigns.change_campaign"),
    }


def campaign_detail(request, slug):
    campaign = _visible_campaign(request, slug)
    response = render(request, "campaigns/detail.html", detail_context(request, campaign))
    patch_vary_headers(response, ["Accept-Language"])
    return response


# --- Gestion des projets (équipe de l'association) ---------------------------
@team_required("campaigns.add_campaign")
@ratelimit(key="user", rate="30/h", method="POST", block=True)
def campaign_create(request):
    form = CampaignForm(request.POST or None, request.FILES or None)
    if request.method == "POST" and form.is_valid():
        campaign = form.save(commit=False)
        campaign.owner = request.user
        campaign.save()
        form.apply_featured(campaign)
        log_event("campaign.created", request=request, target=campaign)
        messages.success(request, "Brouillon enregistré. Relisez-le puis publiez-le.")
        return redirect(campaign.get_absolute_url())
    return render(request, "campaigns/form.html", {"form": form, "is_new": True})


@team_required("campaigns.change_campaign")
def campaign_edit(request, slug):
    campaign = get_object_or_404(Campaign, slug=slug)
    if not campaign.is_editable:
        messages.error(request, "Un projet terminé ne peut plus être modifié.")
        return redirect(campaign.get_absolute_url())
    form = CampaignForm(request.POST or None, request.FILES or None, instance=campaign)
    if request.method == "POST" and form.is_valid():
        form.save()
        form.apply_featured(campaign)
        log_event("campaign.updated", request=request, target=campaign, fields=form.changed_data)
        messages.success(request, "Projet mis à jour.")
        return redirect(campaign.get_absolute_url())
    return render(request, "campaigns/form.html", {"form": form, "campaign": campaign, "is_new": False})


# action -> (statuts de départ autorisés, statut d'arrivée, message)
STATUS_ACTIONS = {
    "publish": ({Campaign.Status.DRAFT, Campaign.Status.PAUSED}, Campaign.Status.ACTIVE, "Projet en ligne."),
    "pause": ({Campaign.Status.ACTIVE}, Campaign.Status.PAUSED, "Projet mis en pause : il n'accepte plus de dons."),
    "close": ({Campaign.Status.ACTIVE, Campaign.Status.PAUSED}, Campaign.Status.CLOSED, "Projet terminé."),
}


@team_required("campaigns.change_campaign")
@require_POST
def campaign_set_status(request, slug, action):
    campaign = get_object_or_404(Campaign, slug=slug)
    if action not in STATUS_ACTIONS:
        raise Http404
    allowed_from, target, message = STATUS_ACTIONS[action]
    if campaign.status not in allowed_from:
        messages.error(request, "Action impossible dans l'état actuel du projet.")
        return redirect(campaign.get_absolute_url())
    previous = campaign.status
    campaign.status = target
    fields = ["status", "updated_at"]
    if target == Campaign.Status.ACTIVE and not campaign.published_at:
        campaign.published_at = timezone.now()
        fields.append("published_at")
    campaign.save(update_fields=fields)
    log_event(f"campaign.{action}", request=request, target=campaign, level="warning", previous=previous)
    messages.success(request, message)
    return redirect(campaign.get_absolute_url())


@team_required()
def dashboard(request):
    from apps.payments import ledger
    from apps.payments.models import Donation, Payout
    from apps.payments.rates import last_update
    from apps.payments.services import available_for_payout, four_eyes

    projects, totals = [], {}
    for c in Campaign.objects.all().order_by("-is_featured", "-created_at"):
        balances = ledger.campaign_balances(c)
        for cur, amount in balances.items():
            totals[cur] = totals.get(cur, 0) + amount
        projects.append(
            {
                "obj": c,
                "progress": c.progress(),
                "balances": balances,
                "available": {cur: available_for_payout(c, cur) for cur in balances},
            }
        )
    succeeded = Donation.objects.filter(status=Donation.Status.SUCCEEDED)
    return render(
        request,
        "campaigns/dashboard.html",
        {
            "projects": projects,
            "totals": dict(sorted(totals.items())),
            "donations_count": succeeded.count(),
            "recent_donations": succeeded.select_related("campaign").order_by("-paid_at")[:10],
            "to_review": Donation.objects.filter(needs_review=True).count(),
            "payouts": Payout.objects.select_related("campaign", "requested_by")[:20],
            "pending_transfers": Donation.objects.filter(
                method="bank_transfer", status__in=[Donation.Status.PENDING, Donation.Status.EXPIRED]
            ).select_related("campaign").order_by("created_at")[:50],
            "mfa_enabled": is_mfa_enabled(request.user),
            "rates_updated": last_update(),
            "four_eyes": four_eyes(),
            "home_currency": settings.HOME_CURRENCY,
        },
    )


# --- Export du registre (équipe) ------------------------------------------------
def _csv_safe(value) -> str:
    """Neutralise les formules quand le fichier est ouvert dans un tableur (injection CSV)."""
    text = "" if value is None else str(value)
    return "'" + text if text[:1] in ("=", "+", "-", "@", "\t", "\r") else text


@team_required("payments.view_donation")
@ratelimit(key="user", rate="20/h", block=True)
def donations_export(request):
    import csv

    from django.http import HttpResponse

    from apps.core.money import format_money
    from apps.payments.models import Donation

    response = HttpResponse(content_type="text/csv; charset=utf-8")
    response["Content-Disposition"] = f'attachment; filename="registre-dons-{timezone.now():%Y%m%d}.csv"'
    response.write("\ufeff")  # BOM : accents corrects à l'ouverture dans Excel
    writer = csv.writer(response, delimiter=";")
    writer.writerow([
        "Référence", "Date de paiement", "Cagnotte", "Montant", "Devise", "Montant lisible", "Moyen", "Prestataire",
        "Réf. prestataire", "Nom", "E-mail", "Pays", "Anonyme", "Montant masqué", "Au nom de", "Message", "À contrôler",
    ])
    qs = Donation.objects.filter(status=Donation.Status.SUCCEEDED).select_related("campaign").order_by("paid_at")
    for d in qs.iterator():
        writer.writerow([_csv_safe(v) for v in (
            d.reference, d.paid_at and d.paid_at.isoformat(), d.campaign.title, d.amount_minor, d.currency,
            format_money(d.amount_minor, d.currency), d.get_method_display(), d.get_provider_display(),
            d.provider_payment_id, d.donor_name, d.donor_email, d.donor_country, "oui" if d.is_anonymous else "non",
            "oui" if d.hide_amount else "non", d.in_honor_of, d.message, "oui" if d.needs_review else "non",
        )])
    log_event("donations.exported", request=request, count=qs.count())
    return response

