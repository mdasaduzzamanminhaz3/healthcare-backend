import json

from django.core.serializers.json import DjangoJSONEncoder

from .models import AuditLog


def _jsonable(value):
    if value is None:
        return None
    return json.loads(json.dumps(value, cls=DjangoJSONEncoder))


def write_audit(request, action, entity_type, entity_id, old_value=None, new_value=None):
    AuditLog.objects.create(
        user=request.user if request.user.is_authenticated else None,
        action=action,
        entity_type=entity_type,
        entity_id=str(entity_id),
        old_value=_jsonable(old_value),
        new_value=_jsonable(new_value),
        ip_address=request.META.get("REMOTE_ADDR"),
    )
