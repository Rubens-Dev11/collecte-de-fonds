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
    from apps.payments.converter import converter_context
    from apps.payments.routing import method_available

    projects = list(Campaign.objects.filter(status=Campaign.Status.ACTIVE)[:6])
    response = render(
        request,
        "core/home.html",
        {
            "projects": projects,
            "featured": projects[0] if projects else None,
            "converter": converter_context(request),
            "crypto_available": method_available("crypto"),
        },
    )
    patch_vary_headers(response, ["Accept-Language"])
    return response


def donate_shortcut(request):
    """« Faire un don » : le projet mis en avant, ou la liste des projets."""
    project = featured_campaign()
    return redirect(project.get_absolute_url() + "#don-titre" if project else "campaign_list")


def campaign_list(request):
    qs = Campaign.objects.filter(status=Campaign.Status.ACTIVE)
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


def detail_context(request, campaign: Campaign, form=None) -> dict:
    from apps.payments.forms import DonationForm
    from apps.payments.rates import rate_table
    from apps.payments.routing import METHODS, methods_by_currency

    form = form or DonationForm(campaign=campaign, request=request)
    by_currency = methods_by_currency()
    payable = [code for code, methods in by_currency.items() if methods]
    table = rate_table()
    rates = {code: str(table[code]) for code in set(payable) | {campaign.currency} if code in table}
    recent = campaign.donations.filter(status="succeeded").order_by("-paid_at")[:8]
    user = request.user
    return {
        "campaign": campaign,
        "form": form,
        "progress": campaign.progress(),
        "donors_count": campaign.donors_count(),
        "recent_donations": recent,
        "methods": METHODS,
        "donation_config": {
            "methods": by_currency,
            "presets": {code: list(CURRENCIES[code].suggested) for code in payable},
            "rates": rates,
            "reference": campaign.currency,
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
            "mfa_enabled": is_mfa_enabled(request.user),
            "rates_updated": last_update(),
            "four_eyes": four_eyes(),
            "home_currency": settings.HOME_CURRENCY,
        },
    )
