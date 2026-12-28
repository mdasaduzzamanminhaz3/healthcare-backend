from datetime import datetime, timedelta

from django.db.models import Q
from django.shortcuts import get_object_or_404
from rest_framework import status
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.models import Role
from accounts.permissions import role_permission
from billing.models import Invoice
from billing.serializers import InvoiceSerializer
from lab.models import LabOrder
from lab.serializers import LabOrderSerializer

from .audit import write_audit
from .models import Appointment, Branch, Doctor, DoctorSchedule, Notification, Patient
from .serializers import (
    AppointmentSerializer,
    BranchSerializer,
    DoctorSerializer,
    PatientSerializer,
    ScheduleSerializer,
)

STAFF = (Role.ADMIN, Role.RECEPTIONIST, Role.DOCTOR, Role.LAB_TECH, Role.PATHOLOGIST)
DAYS = ["MONDAY", "TUESDAY", "WEDNESDAY", "THURSDAY", "FRIDAY", "SATURDAY", "SUNDAY"]


class BranchListView(APIView):
    permission_classes = [AllowAny]

    def get(self, request):
        return Response(BranchSerializer(Branch.objects.all(), many=True).data)


class DoctorListView(APIView):
    permission_classes = [AllowAny]

    def get(self, request):
        doctors = Doctor.objects.select_related("user", "primary_branch").order_by("user__full_name")
        return Response(DoctorSerializer(doctors, many=True).data)


class DoctorSlotsView(APIView):
    permission_classes = [AllowAny]

    def get(self, request, doctor_id):
        doctor = get_object_or_404(Doctor, id=doctor_id)
        date_str = request.query_params.get("date", "")
        try:
            date = datetime.strptime(date_str, "%Y-%m-%d").date()
        except ValueError:
            return Response({"detail": "date query is required in YYYY-MM-DD format"},
                            status=status.HTTP_400_BAD_REQUEST)
        schedule = DoctorSchedule.objects.filter(
            doctor=doctor, day_of_week=DAYS[date.weekday()], is_available=True
        ).first()
        if not schedule:
            return Response({"doctor_id": str(doctor.id), "date": date_str, "slots": []})
        booked = set(
            Appointment.objects.filter(doctor=doctor, appointment_date=date)
            .exclude(status=Appointment.Status.CANCELLED)
            .values_list("slot_time", flat=True)
        )
        slots = []
        current = datetime.combine(date, schedule.start_time)
        end = datetime.combine(date, schedule.end_time)
        while current < end:
            slots.append({
                "time": current.strftime("%H:%M"),
                "available": current.time() not in booked,
            })
            current += timedelta(minutes=schedule.slot_duration_minutes)
        return Response({
            "doctor_id": str(doctor.id), "date": date_str,
            "branch_id": str(schedule.branch_id), "slots": slots,
        })


class DoctorScheduleView(APIView):
    permission_classes = [role_permission(Role.ADMIN, Role.RECEPTIONIST, Role.DOCTOR)]

    def patch(self, request, doctor_id):
        doctor = get_object_or_404(Doctor, id=doctor_id)
        if request.user.role == Role.DOCTOR and doctor.user_id != request.user.id:
            return Response({"detail": "You can only change your own schedule"},
                            status=status.HTTP_403_FORBIDDEN)
        serializer = ScheduleSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        schedule, _ = DoctorSchedule.objects.update_or_create(
            doctor=doctor, branch=data["branch"], day_of_week=data["day_of_week"],
            defaults={k: data[k] for k in
                      ("start_time", "end_time", "slot_duration_minutes", "is_available")},
        )
        write_audit(request, "DOCTOR_SCHEDULE_UPDATED", "doctor_schedules", schedule.id,
                    new_value=ScheduleSerializer(schedule).data)
        notified = 0
        if not schedule.is_available:
            affected = Appointment.objects.filter(
                doctor=doctor, branch=schedule.branch,
                status=Appointment.Status.CONFIRMED,
                appointment_date__gte=datetime.now().date(),
            ).select_related("patient__user")
            for appt in affected:
                if DAYS[appt.appointment_date.weekday()] != schedule.day_of_week:
                    continue
                if appt.patient.user_id:
                    Notification.objects.create(
                        user_id=appt.patient.user_id,
                        title="Schedule changed",
                        message=(f"Dr. {doctor.user.full_name} is unavailable on "
                                 f"{appt.appointment_date}. Please contact the branch to reschedule."),
                        type="SCHEDULE_CHANGE",
                    )
                    notified += 1
        return Response({"schedule": ScheduleSerializer(schedule).data,
                         "notified_patients": notified})


class PatientSearchView(APIView):
    permission_classes = [role_permission(*STAFF)]

    def get(self, request):
        q = request.query_params.get("q", "").strip()
        if not q:
            return Response({"detail": "q query is required"}, status=status.HTTP_400_BAD_REQUEST)
        patients = Patient.objects.filter(
            Q(full_name__icontains=q) | Q(phone__icontains=q) | Q(health_id__icontains=q)
        )[:20]
        return Response(PatientSerializer(patients, many=True).data)


def patient_access_denied(request, patient):
    return request.user.role == Role.PATIENT and patient.user_id != request.user.id


class PatientHistoryView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, patient_id):
        patient = get_object_or_404(Patient, id=patient_id)
        if patient_access_denied(request, patient):
            return Response({"detail": "You can only view your own history"},
                            status=status.HTTP_403_FORBIDDEN)
        appointments = patient.appointments.select_related("patient", "doctor__user", "branch")
        lab_orders = patient.lab_orders.select_related("patient", "branch")
        invoices = patient.invoices.select_related("patient", "branch").prefetch_related("transactions")
        return Response({
            "patient": PatientSerializer(patient).data,
            "appointments": AppointmentSerializer(appointments, many=True).data,
            "lab_orders": LabOrderSerializer(lab_orders, many=True).data,
            "invoices": InvoiceSerializer(invoices, many=True).data,
        })


class PatientUpdateView(APIView):
    permission_classes = [role_permission(Role.ADMIN, Role.RECEPTIONIST, Role.PATIENT)]

    def patch(self, request, patient_id):
        patient = get_object_or_404(Patient, id=patient_id)
        if patient_access_denied(request, patient):
            return Response({"detail": "You can only update your own profile"},
                            status=status.HTTP_403_FORBIDDEN)
        version = request.data.get("version")
        if version is None:
            return Response({"detail": "version is required"}, status=status.HTTP_400_BAD_REQUEST)
        serializer = PatientSerializer(patient, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        updates = {k: v for k, v in serializer.validated_data.items() if k != "version"}
        updated = Patient.objects.filter(id=patient.id, version=version).update(
            **updates, version=version + 1
        )
        if not updated:
            return Response(
                {"detail": "This record was changed by someone else. Please refresh and try again."},
                status=status.HTTP_409_CONFLICT,
            )
        patient.refresh_from_db()
        write_audit(request, "PATIENT_UPDATED", "patients", patient.id,
                    new_value=PatientSerializer(patient).data)
        return Response(PatientSerializer(patient).data)
