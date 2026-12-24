from django.contrib import admin

from .admin_mixins import ReadOnlyAdmin
from .models import AuditLog


@admin.register(AuditLog)
class AuditLogAdmin(ReadOnlyAdmin):
    list_display = ("created_at", "level", "action", "actor_email", "target_type", "target_id", "ip")
    list_filter = ("level", "action")
    search_fields = ("action", "actor_email", "target_id", "ip")
    date_hierarchy = "created_at"
