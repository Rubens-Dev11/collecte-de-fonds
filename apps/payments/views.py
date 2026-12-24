import logging

from django.conf import settings
from django.contrib import messages
from django.http import Http404, HttpResponse, HttpResponseBadRequest, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_http_methods, require_POST
from django_ratelimit.decorators import ratelimit

from apps.campaigns.models import Campaign
from apps.campaigns.views import detail_context
from apps.core.audit import log_event
from apps.core.net import client_ip
from apps.core.permissions import team_required
from apps.core.turnstile import verify_turnstile

from . import ledger
from .converter import converter_context
from .forms import DonationForm, PayoutRequestForm
from .models import Donation
from .providers import InvalidWebhook, ProviderError, get_provider, provider_names
from .providers.sandbox import set_outcome
from .services import (
    DonationError,
    PayoutError,
    create_donation,
    four_eyes,
    handle_webhook,
    refresh_donation,
    request_payout,
)

security_log = logging.getLogger("apps.security")
MAX_WEBHOOK_BODY = 256 * 1024


@require_POST
@ratelimit(key="ip", rate="8/m", method="POST", block=True)
@ratelimit(key="ip", rate="40/h", method="POST", block=True)
def donate(request, slug):
    campaign = get_object_or_404(Campaign, slug=slug)
    form = DonationForm(request.POST, campaign=campaign, request=request)
    if form.is_valid():
        if not verify_turnstile(request.POST.get("cf-turnstile-response", ""), client_ip(request)):
            form.add_error(None, "La vérification anti-robot a échoué. Réessayez.")
        else:
            data = form.cleaned_data
            try:
                donation = create_donation(
                    campaign=campaign,
                    amount_minor=data["amount_minor"],
                    currency=data["currency"],
                    method=data["method"],
                    donor_email=data["donor_email"],
                    donor_name=data["donor_name"],
                    is_anonymous=data["is_anonymous"],
                    hide_amount=data["hide_amount"],
                    donor_country=data["donor_country"],
                    in_honor_of=data["in_honor_of"],
                    message=data["message"],
                    user=request.user,
                    ip=client_ip(request),
                    request=request,
                )
            except DonationError as exc:
                form.add_error(None, str(exc))
            else:
                if donation.method == "bank_transfer":
                    return redirect("bank_transfer_instructions", pk=donation.pk)
                return redirect("checkout_redirect", pk=donation.pk)
    return render(request, "campaigns/detail.html", detail_context(request, campaign, form), status=400)


def checkout_redirect(request, pk):
    donation = get_object_or_404(Donation, pk=pk)
    provider = get_provider(donation.provider)
    if donation.status != Donation.Status.PENDING or not provider.is_allowed_checkout_url(donation.checkout_url):
        return redirect("donation_status", pk=donation.pk)
    return render(request, "payments/redirect.html", {"donation": donation, "provider": provider})


@ratelimit(key="ip", rate="30/m", block=True)
def donation_return(request, pk):
    donation = get_object_or_404(Donation, pk=pk)
    provider = get_provider(donation.provider)
    # Les paramètres d'URL ne sont que des indices : le statut est relu côté serveur.
    refresh_donation(donation, provider.return_hints(request.GET), min_interval=2)
    return redirect("donation_status", pk=donation.pk)


@ratelimit(key="ip", rate="60/m", block=True)
def donation_status(request, pk):
    donation = get_object_or_404(Donation.objects.select_related("campaign"), pk=pk)
    if donation.method == "bank_transfer":
        return redirect("bank_transfer_instructions", pk=donation.pk)
    if donation.status in (Donation.Status.PENDING, Donation.Status.CREATED):
        donation = refresh_donation(donation, min_interval=5)
    return render(request, "payments/status.html", {"donation": donation})


@csrf_exempt  # authentifié par signature du fournisseur, pas par cookie
@require_http_methods(["GET", "POST"])
@ratelimit(key="ip", rate="300/m", block=True)
def payment_webhook(request, provider):
    if provider not in provider_names() or provider == "sandbox":
        raise Http404
    if request.method == "GET":
        return HttpResponse("ok", content_type="text/plain")  # test de disponibilité (CinetPay)
    if len(request.body) > MAX_WEBHOOK_BODY:
        return HttpResponse(status=413)
    try:
        result = handle_webhook(provider, request)
    except InvalidWebhook as exc:
        security_log.warning("webhook rejected provider=%s ip=%s reason=%s", provider, client_ip(request), exc)
        return HttpResponseBadRequest("invalid")
    except ProviderError:
        return HttpResponse("retry later", status=503)
    return JsonResponse({"result": result})


@require_http_methods(["GET", "POST"])
def sandbox_checkout(request, reference):
    if not settings.PAYMENTS["SANDBOX_ENABLED"]:
        raise Http404
    donation = get_object_or_404(Donation.objects.select_related("campaign"), reference=reference, provider="sandbox")
    if request.method == "POST":
        outcome = request.POST.get("outcome")
        if outcome not in {"succeeded", "failed", "cancelled", "tampered"}:
            return HttpResponseBadRequest("outcome")
        set_outcome(donation.reference, outcome)
        return redirect("donation_return", pk=donation.pk)
    return render(request, "payments/sandbox.html", {"donation": donation})


@team_required("payments.add_payout")
@ratelimit(key="user", rate="10/h", method="POST", block=True)
def payout_request(request, pk):
    campaign = get_object_or_404(Campaign, pk=pk)
    balances = {c: v for c, v in ledger.campaign_balances(campaign).items() if v > 0}
    form = PayoutRequestForm(request.POST or None, balances=balances)
    if request.method == "POST" and form.is_valid():
        data = form.cleaned_data
        try:
            request_payout(
                campaign=campaign,
                user=request.user,
                amount_minor=data["amount_minor"],
                currency=data["currency"],
                method=data["method"],
                destination=data["destination"],
                request=request,
            )
        except PayoutError as exc:
            form.add_error(None, str(exc))
        else:
            messages.success(request, "Demande de retrait enregistrée. Elle doit maintenant être approuvée dans l'administration.")
            return redirect("dashboard")
    elif request.method == "POST":
        log_event("payout.request_invalid", request=request, target=campaign)
    return render(
        request,
        "payments/payout_form.html",
        {"campaign": campaign, "form": form, "balances": balances, "four_eyes": four_eyes()},
    )


def converter(request):
    return render(request, "payments/converter.html", {"converter": converter_context(request, request.GET)})


# --- Virement bancaire --------------------------------------------------------
@ratelimit(key="ip", rate="60/m", block=True)
def bank_transfer_instructions(request, pk):
    from .providers.bank_transfer import build as build_bank

    donation = get_object_or_404(Donation.objects.select_related("campaign"), pk=pk, method="bank_transfer")
    if donation.status in (Donation.Status.PENDING, Donation.Status.CREATED):
        donation = refresh_donation(donation, min_interval=60)
    provider = build_bank()
    return render(request, "payments/bank_transfer.html", {
        "donation": donation,
        "account_lines": provider.account_lines(donation.currency),
        "expiry_days": provider.expiry_days(),
    })


@team_required("payments.change_donation")
@require_POST
@ratelimit(key="user", rate="60/h", block=True)
def bank_transfer_confirm(request, pk):
    from django.contrib import messages

    from .forms import BankTransferConfirmForm
    from .services import BankTransferError, confirm_bank_transfer

    donation = get_object_or_404(Donation, pk=pk, method="bank_transfer")
    form = BankTransferConfirmForm(request.POST, currency=donation.currency)
    if not form.is_valid():
        messages.error(request, " ".join(e for errs in form.errors.values() for e in errs))
        return redirect("dashboard")
    try:
        result = confirm_bank_transfer(
            donation, request.user, amount_minor=form.cleaned_data["amount_minor"],
            bank_reference=form.cleaned_data["bank_reference"], request=request,
        )
    except BankTransferError as exc:
        messages.error(request, str(exc))
    else:
        if result.status == Donation.Status.SUCCEEDED:
            messages.success(request, f"Virement {donation.reference} confirmé et comptabilisé.")
        else:
            messages.warning(request, f"Virement {donation.reference} non confirmé : vérifiez-le dans l'administration.")
    return redirect("dashboard")

