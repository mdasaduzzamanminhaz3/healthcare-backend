from rest_framework import serializers

from .models import LabOrder, LabReport


class LabOrderSerializer(serializers.ModelSerializer):
    patient_name = serializers.CharField(source="patient.full_name")
    health_id = serializers.CharField(source="patient.health_id")
    branch_name = serializers.CharField(source="branch.name")

    class Meta:
        model = LabOrder
        fields = ["id", "tracking_id", "patient", "patient_name", "health_id", "doctor",
                  "branch", "branch_name", "test_name", "price", "status",
                  "created_at", "updated_at"]


class LabReportSerializer(serializers.ModelSerializer):
    class Meta:
        model = LabReport
        fields = "__all__"
