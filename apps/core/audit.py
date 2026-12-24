"""Écriture dans le journal d'audit."""

import logging

from .models import AuditLog
from .net import client_ip

logger = logging.getLogger("apps.audit")


def log_event(action: str, *, request=None, actor=None, target=None, level: str = "info", **data) -> AuditLog:
    if actor is None and request is not None and getattr(request, "user", None) is not None:
        if request.user.is_authenticated:
            actor = request.user

    entry = AuditLog(
        action=action,
        level=level,
        actor_id=getattr(actor, "pk", None),
        actor_email=(getattr(actor, "email", "") or "")[:254],
        data=_jsonable(data),
    )
    if target is not None:
        entry.target_type = target._meta.label_lower
        entry.target_id = str(target.pk)
    if request is not None:
        entry.ip = client_ip(request) or None
        entry.user_agent = request.META.get("HTTP_USER_AGENT", "")[:255]
    entry.save()

    log = logger.warning if level != "info" else logger.info
    log("audit action=%s level=%s actor=%s target=%s:%s", action, level, entry.actor_email or "-", entry.target_type, entry.target_id)
    return entry


def _jsonable(value):
    if isinstance(value, dict):
        return {str(k): _jsonable(v) for k, v in value.items()}
    if isinstance(value, (list, tuple, set)):
        return [_jsonable(v) for v in value]
    if isinstance(value, (str, int, float, bool)) or value is None:
        return value
    return str(value)
