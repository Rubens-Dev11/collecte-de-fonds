from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import redirect, render

from apps.core.audit import log_event

from .forms import ProfileForm


@login_required
def profile(request):
    form = ProfileForm(request.POST or None, instance=request.user)
    if request.method == "POST" and form.is_valid():
        form.save()
        log_event("account.profile_updated", request=request, target=request.user)
        messages.success(request, "Profil mis à jour.")
        return redirect("dashboard")
    return render(request, "accounts/profile.html", {"form": form})
