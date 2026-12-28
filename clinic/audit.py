from .models import AuditLog


def write_audit(request, action, entity_type, entity_id, old_value=None, new_value=None):
    AuditLog.objects.create(
        user=request.user if request.user.is_authenticated else None,
        action=action,
        entity_type=entity_type,
        entity_id=str(entity_id),
        old_value=old_value,
        new_value=new_value,
        ip_address=request.META.get("REMOTE_ADDR"),
    )
