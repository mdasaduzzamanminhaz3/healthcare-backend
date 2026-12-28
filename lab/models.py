import uuid

from django.conf import settings
from django.db import models


class LabOrder(models.Model):
    class Status(models.TextChoices):
        ORDERED = "ORDERED", "Ordered"
        SAMPLE_COLLECTED = "SAMPLE_COLLECTED", "Sample Collected"
        IN_LAB_PROCESSING = "IN_LAB_PROCESSING", "In Lab Processing"
        PENDING_APPROVAL = "PENDING_APPROVAL", "Pending Approval"
        APPROVED = "APPROVED", "Approved"
        DELIVERED = "DELIVERED", "Delivered"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    tracking_id = models.CharField(max_length=20, unique=True)
    patient = models.ForeignKey("clinic.Patient", on_delete=models.PROTECT, related_name="lab_orders")
    doctor = models.ForeignKey(
        "clinic.Doctor", null=True, blank=True, on_delete=models.SET_NULL, related_name="lab_orders"
    )
    branch = models.ForeignKey("clinic.Branch", on_delete=models.PROTECT, related_name="lab_orders")
    test_name = models.CharField(max_length=150)
    price = models.DecimalField(max_digits=10, decimal_places=2)
    status = models.CharField(max_length=25, choices=Status.choices, default=Status.ORDERED)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]


class LabReport(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    lab_order = models.ForeignKey(LabOrder, on_delete=models.CASCADE, related_name="reports")
    version = models.PositiveIntegerField()
    result_data = models.JSONField()
    summary_notes = models.TextField(blank=True)
    approved_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True,
        on_delete=models.SET_NULL, related_name="approved_reports",
    )
    approved_at = models.DateTimeField(null=True, blank=True)
    revision_reason = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-version"]
        unique_together = ("lab_order", "version")
