from django.urls import path

from . import views

urlpatterns = [
    path("projets/<slug:slug>/donner/", views.donate, name="donate"),
    path("dons/<uuid:pk>/", views.donation_status, name="donation_status"),
    path("dons/<uuid:pk>/redirection/", views.checkout_redirect, name="checkout_redirect"),
    path("dons/<uuid:pk>/retour/", views.donation_return, name="donation_return"),
    path("dons/<uuid:pk>/virement/", views.bank_transfer_instructions, name="bank_transfer_instructions"),
    path("espace-association/virements/<uuid:pk>/confirmer/", views.bank_transfer_confirm, name="bank_transfer_confirm"),
    path("webhooks/<str:provider>/", views.payment_webhook, name="payment_webhook"),
    path("paiement/bac-a-sable/<str:reference>/", views.sandbox_checkout, name="sandbox_checkout"),
    path("convertisseur/", views.converter, name="converter"),
    path("espace-association/projets/<int:pk>/retrait/", views.payout_request, name="payout_request"),
]
