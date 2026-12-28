from collections import Counter

from django.utils import timezone
from rest_framework import serializers
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.models import Role
from accounts.permissions import role_permission
from billing.views import billing_summary
from lab.models import LabOrder

from .models import Appointment, AuditLog, Branch, Doctor, Patient, QueueEntry


class AuditLogSerializer(serializers.ModelSerializer):
    user_email = serializers.EmailField(source="user.email", allow_null=True)

    class Meta:
        model = AuditLog
        fields = ["id", "user", "user_email", "action", "entity_type", "entity_id",
                  "old_value", "new_value", "ip_address", "created_at"]


class AnalyticsView(APIView):
    permission_classes = [role_permission(Role.ADMIN)]

    def get(self, request):
        today = timezone.localdate()
        return Response({
            "date": str(today),
            "total_patients": Patient.objects.count(),
            "total_doctors": Doctor.objects.count(),
            "total_branches": Branch.objects.count(),
            "total_appointments": Appointment.objects.count(),
            "appointments_today": Appointment.objects.filter(appointment_date=today).count(),
            "total_lab_orders": LabOrder.objects.count(),
            "lab_reports_pending_approval": LabOrder.objects.filter(
                status=LabOrder.Status.PENDING_APPROVAL).count(),
            "patients_waiting_now": QueueEntry.objects.filter(
                queue_date=today, status=QueueEntry.Status.WAITING).count(),
            "appointments_by_status": dict(Counter(
                Appointment.objects.values_list("status", flat=True))),
            "lab_orders_by_status": dict(Counter(
                LabOrder.objects.values_list("status", flat=True))),
            "billing": billing_summary(),
        })


class AuditLogView(APIView):
    permission_classes = [role_permission(Role.ADMIN)]

    def get(self, request):
        qs = AuditLog.objects.select_related("user")
        if request.query_params.get("entity_type"):
            qs = qs.filter(entity_type=request.query_params["entity_type"])
        if request.query_params.get("action"):
            qs = qs.filter(action=request.query_params["action"])
        limit = min(int(request.query_params.get("limit", 50)), 200)
        return Response(AuditLogSerializer(qs[:limit], many=True).data)
