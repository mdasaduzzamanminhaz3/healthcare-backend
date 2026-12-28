from rest_framework import serializers

from .models import Appointment, Branch, Doctor, DoctorSchedule, Notification, Patient, QueueEntry


class BranchSerializer(serializers.ModelSerializer):
    class Meta:
        model = Branch
        fields = "__all__"


class DoctorSerializer(serializers.ModelSerializer):
    full_name = serializers.CharField(source="user.full_name")
    email = serializers.EmailField(source="user.email")
    branch_name = serializers.CharField(source="primary_branch.name")
    branch_code = serializers.CharField(source="primary_branch.code")

    class Meta:
        model = Doctor
        fields = ["id", "user", "full_name", "email", "specialization",
                  "consultation_fee", "primary_branch", "branch_name", "branch_code"]


class ScheduleSerializer(serializers.ModelSerializer):
    class Meta:
        model = DoctorSchedule
        fields = "__all__"
        read_only_fields = ["id", "doctor"]


class PatientSerializer(serializers.ModelSerializer):
    class Meta:
        model = Patient
        fields = ["id", "user", "health_id", "full_name", "phone", "date_of_birth",
                  "gender", "blood_group", "version", "created_at"]
        read_only_fields = ["id", "user", "health_id", "created_at"]


class AppointmentSerializer(serializers.ModelSerializer):
    patient_name = serializers.CharField(source="patient.full_name")
    health_id = serializers.CharField(source="patient.health_id")
    doctor_name = serializers.CharField(source="doctor.user.full_name")
    branch_name = serializers.CharField(source="branch.name")

    class Meta:
        model = Appointment
        fields = ["id", "patient", "patient_name", "health_id", "doctor", "doctor_name",
                  "branch", "branch_name", "appointment_date", "slot_time",
                  "serial_number", "status", "version", "created_at"]


class QueueEntrySerializer(serializers.ModelSerializer):
    patient_name = serializers.CharField(source="appointment.patient.full_name")
    health_id = serializers.CharField(source="appointment.patient.health_id")
    slot_time = serializers.TimeField(source="appointment.slot_time")
    appointment_status = serializers.CharField(source="appointment.status")

    class Meta:
        model = QueueEntry
        fields = ["id", "appointment", "doctor", "branch", "queue_date", "serial_number",
                  "status", "patient_name", "health_id", "slot_time",
                  "appointment_status", "called_at", "completed_at"]


class NotificationSerializer(serializers.ModelSerializer):
    class Meta:
        model = Notification
        fields = "__all__"
