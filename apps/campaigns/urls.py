from django.urls import path

from . import views

urlpatterns = [
    path("", views.home, name="home"),
    path("faire-un-don/", views.donate_shortcut, name="donate_shortcut"),
    path("projets/", views.campaign_list, name="campaign_list"),
    path("projets/nouveau/", views.campaign_create, name="campaign_create"),
    path("projets/<slug:slug>/", views.campaign_detail, name="campaign_detail"),
    path("projets/<slug:slug>/modifier/", views.campaign_edit, name="campaign_edit"),
    path("projets/<slug:slug>/statut/<str:action>/", views.campaign_set_status, name="campaign_set_status"),
    path("espace-association/", views.dashboard, name="dashboard"),
    path("espace-association/registre.csv", views.donations_export, name="donations_export"),
]
