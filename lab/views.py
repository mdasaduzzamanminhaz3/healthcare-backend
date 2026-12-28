from django.db import transaction
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import serializers, status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.models import Role
from accounts.permissions import role_permission
from clinic.audit import write_audit
from clinic.models import Branch, Doctor, Notification, Patient

from .models import LabOrder, LabReport
from .serializers import LabOrderSerializer, LabReportSerializer

STATUS_FLOW = {
    "ORDERED": {"SAMPLE_COLLECTED"},
    "SAMPLE_COLLECTED": {"IN_LAB_PROCESSING"},
    "IN_LAB_PROCESSING": set(),
    "PENDING_APPROVAL": set(),
    "APPROVED": {"DELIVERED"},
    "DELIVERED": set(),
}


class CreateOrderSerializer(serializers.Serializer):
    patient_id = serializers.UUIDField()
    doctor_id = serializers.UUIDField(required=False, allow_null=True)
    branch_id = serializers.UUIDField()
    test_name = serializers.CharField(max_length=150)
    price = serializers.DecimalField(max_digits=10, decimal_places=2)


class LabOrderView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        qs = LabOrder.objects.select_related("patient", "branch")
        if request.user.role == Role.PATIENT:
            qs = qs.filter(patient__user=request.user)
        if request.query_params.get("status"):
            qs = qs.filter(status=request.query_params["status"])
        if request.query_params.get("branch_id"):
            qs = qs.filter(branch_id=request.query_params["branch_id"])
        return Response(LabOrderSerializer(qs, many=True).data)

    def post(self, request):
        if request.user.role not in (Role.RECEPTIONIST, Role.DOCTOR, Role.LAB_TECH, Role.ADMIN):
            return Response({"detail": "You cannot create lab orders"},
                            status=status.HTTP_403_FORBIDDEN)
        serializer = CreateOrderSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        patient = get_object_or_404(Patient, id=data["patient_id"])
        branch = get_object_or_404(Branch, id=data["branch_id"])
        doctor = get_object_or_404(Doctor, id=data["doctor_id"]) if data.get("doctor_id") else None
        year = timezone.now().year
        count = LabOrder.objects.filter(tracking_id__startswith=f"LAB-{year}-").count() + 1
        order = LabOrder.objects.create(
            tracking_id=f"LAB-{year}-{count:04d}", patient=patient, doctor=doctor,
            branch=branch, test_name=data["test_name"], price=data["price"],
        )
        write_audit(request, "LAB_ORDER_CREATED", "lab_orders", order.id,
                    new_value={"tracking_id": order.tracking_id})
        return Response(LabOrderSerializer(order).data, status=status.HTTP_201_CREATED)


class LabOrderStatusView(APIView):
    permission_classes = [role_permission(Role.LAB_TECH, Role.PATHOLOGIST, Role.RECEPTIONIST, Role.ADMIN)]

    def patch(self, request, order_id):
        order = get_object_or_404(LabOrder, id=order_id)
        new_status = request.data.get("status")
        if new_status not in STATUS_FLOW.get(order.status, set()):
            return Response(
                {"detail": f"Cannot move lab order from {order.status} to {new_status}. "
                           "Reports move to PENDING_APPROVAL by submitting a report and to "
                           "APPROVED only through the approve endpoint."},
                status=status.HTTP_400_BAD_REQUEST)
        order.status = new_status
        order.save(update_fields=["status", "updated_at"])
        write_audit(request, "LAB_ORDER_STATUS_UPDATED", "lab_orders", order.id,
                    new_value={"status": new_status})
        return Response(LabOrderSerializer(order).data)


class SubmitReportSerializer(serializers.Serializer):
    result_data = serializers.JSONField()
    summary_notes = serializers.CharField(required=False, allow_blank=True, default="")
    revision_reason = serializers.CharField(required=False, allow_blank=True, default="")


class LabReportView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, order_id):
        order = get_object_or_404(LabOrder.objects.select_related("patient", "branch"), id=order_id)
        if request.user.role == Role.PATIENT:
            if order.patient.user_id != request.user.id:
                return Response({"detail": "You can only view your own reports"},
                                status=status.HTTP_403_FORBIDDEN)
            if order.status not in (LabOrder.Status.APPROVED, LabOrder.Status.DELIVERED):
                return Response({"detail": "Report is not approved yet"},
                                status=status.HTTP_403_FORBIDDEN)
        reports = order.reports.all()
        return Response({
            "order": LabOrderSerializer(order).data,
            "latest_report": LabReportSerializer(reports.first()).data if reports.exists() else None,
            "versions": LabReportSerializer(reports, many=True).data,
        })

    def post(self, request, order_id):
        if request.user.role not in (Role.LAB_TECH, Role.PATHOLOGIST, Role.ADMIN):
            return Response({"detail": "You cannot submit reports"},
                            status=status.HTTP_403_FORBIDDEN)
        order = get_object_or_404(LabOrder, id=order_id)
        serializer = SubmitReportSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        if order.status not in ("IN_LAB_PROCESSING", "PENDING_APPROVAL", "APPROVED", "DELIVERED"):
            return Response({"detail": "Report can only be submitted after lab processing starts"},
                            status=status.HTTP_400_BAD_REQUEST)
        correcting = order.status in ("APPROVED", "DELIVERED")
        if correcting and not data["revision_reason"]:
            return Response({"detail": "revision_reason is required when correcting an approved report"},
                            status=status.HTTP_400_BAD_REQUEST)
        with transaction.atomic():
            latest = order.reports.order_by("-version").first()
            report = LabReport.objects.create(
                lab_order=order, version=(latest.version + 1) if latest else 1,
                result_data=data["result_data"], summary_notes=data["summary_notes"],
                revision_reason=data["revision_reason"],
            )
            order.status = LabOrder.Status.PENDING_APPROVAL
            order.save(update_fields=["status", "updated_at"])
            write_audit(request,
                        "LAB_REPORT_CORRECTED" if correcting else "LAB_REPORT_SUBMITTED",
                        "lab_reports", report.id, new_value={"version": report.version})
        return Response(LabReportSerializer(report).data, status=status.HTTP_201_CREATED)


class ApproveReportView(APIView):
    permission_classes = [role_permission(Role.PATHOLOGIST, Role.DOCTOR)]

    def post(self, request, order_id):
        order = get_object_or_404(LabOrder.objects.select_related("patient"), id=order_id)
        if order.status != LabOrder.Status.PENDING_APPROVAL:
            return Response({"detail": "Only a report pending approval can be approved"},
                            status=status.HTTP_400_BAD_REQUEST)
        with transaction.atomic():
            report = order.reports.order_by("-version").first()
            report.approved_by = request.user
            report.approved_at = timezone.now()
            report.save(update_fields=["approved_by", "approved_at"])
            order.status = LabOrder.Status.APPROVED
            order.save(update_fields=["status", "updated_at"])
            if order.patient.user_id:
                Notification.objects.create(
                    user_id=order.patient.user_id, title="Lab report ready",
                    message=f"Your {order.test_name} report ({order.tracking_id}) is ready.",
                    type="LAB_REPORT",
                )
            write_audit(request, "LAB_REPORT_APPROVED", "lab_reports", report.id)
        return Response({"order": LabOrderSerializer(order).data,
                         "report": LabReportSerializer(report).data})
