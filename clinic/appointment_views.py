import time as time_module
from datetime import datetime, timedelta

from django.db import IntegrityError, OperationalError, transaction
from django.db.models import Max
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import serializers, status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.models import Role
from accounts.permissions import role_permission

from .audit import write_audit
from .models import Appointment, Branch, Doctor, DoctorSchedule, Notification, Patient, QueueEntry
from .serializers import AppointmentSerializer, NotificationSerializer, QueueEntrySerializer
from .views import DAYS


class BookSerializer(serializers.Serializer):
    patient_id = serializers.UUIDField(required=False)
    doctor_id = serializers.UUIDField()
    branch_id = serializers.UUIDField(required=False)
    appointment_date = serializers.DateField()
    slot_time = serializers.TimeField()


class AppointmentView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        qs = Appointment.objects.select_related("patient", "doctor__user", "branch")
        user = request.user
        if user.role == Role.PATIENT:
            qs = qs.filter(patient__user=user)
        elif user.role == Role.DOCTOR:
            qs = qs.filter(doctor__user=user)
        if request.query_params.get("date"):
            qs = qs.filter(appointment_date=request.query_params["date"])
        if request.query_params.get("doctor_id"):
            qs = qs.filter(doctor_id=request.query_params["doctor_id"])
        if request.query_params.get("status"):
            qs = qs.filter(status=request.query_params["status"])
        return Response(AppointmentSerializer(qs, many=True).data)

    def post(self, request):
        for attempt in range(5):
            try:
                return self._book(request)
            except OperationalError:
                if attempt == 4:
                    return Response(
                        {"detail": "This slot has just been booked. Please select another slot."},
                        status=status.HTTP_409_CONFLICT)
                time_module.sleep(0.2)

    def _book(self, request):
        if request.user.role not in (Role.PATIENT, Role.RECEPTIONIST, Role.ADMIN):
            return Response({"detail": "You cannot book appointments"},
                            status=status.HTTP_403_FORBIDDEN)
        serializer = BookSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        idempotency_key = request.headers.get("Idempotency-Key") or None
        if idempotency_key:
            existing = Appointment.objects.filter(idempotency_key=idempotency_key).first()
            if existing:
                return Response(AppointmentSerializer(existing).data, status=status.HTTP_200_OK)
        if data["appointment_date"] < timezone.localdate():
            return Response({"detail": "Appointment date cannot be in the past"},
                            status=status.HTTP_400_BAD_REQUEST)
        if request.user.role == Role.PATIENT:
            patient = get_object_or_404(Patient, user=request.user)
        else:
            if not data.get("patient_id"):
                return Response({"detail": "patient_id is required"},
                                status=status.HTTP_400_BAD_REQUEST)
            patient = get_object_or_404(Patient, id=data["patient_id"])
        doctor = get_object_or_404(Doctor, id=data["doctor_id"])
        try:
            with transaction.atomic():
                schedule = (
                    DoctorSchedule.objects.select_for_update()
                    .filter(doctor=doctor, day_of_week=DAYS[data["appointment_date"].weekday()],
                            is_available=True)
                    .first()
                )
                if not schedule:
                    return Response({"detail": "Doctor is not available on this day"},
                                    status=status.HTTP_400_BAD_REQUEST)
                if data.get("branch_id") and str(schedule.branch_id) != str(data["branch_id"]):
                    return Response({"detail": "Doctor does not sit at this branch on this day"},
                                    status=status.HTTP_400_BAD_REQUEST)
                slot = data["slot_time"]
                start = datetime.combine(data["appointment_date"], schedule.start_time)
                end = datetime.combine(data["appointment_date"], schedule.end_time)
                slot_dt = datetime.combine(data["appointment_date"], slot)
                offset = (slot_dt - start).total_seconds() / 60
                if slot_dt < start or slot_dt >= end or offset % schedule.slot_duration_minutes:
                    return Response({"detail": "Invalid slot time for this doctor"},
                                    status=status.HTTP_400_BAD_REQUEST)
                clash = Appointment.objects.filter(
                    doctor=doctor, appointment_date=data["appointment_date"], slot_time=slot
                ).exclude(status=Appointment.Status.CANCELLED).exists()
                if clash:
                    return Response(
                        {"detail": "This slot has just been booked. Please select another slot."},
                        status=status.HTTP_409_CONFLICT)
                last = Appointment.objects.filter(
                    doctor=doctor, branch=schedule.branch,
                    appointment_date=data["appointment_date"],
                ).exclude(status=Appointment.Status.CANCELLED).aggregate(m=Max("serial_number"))["m"]
                appointment = Appointment.objects.create(
                    patient=patient, doctor=doctor, branch=schedule.branch,
                    appointment_date=data["appointment_date"], slot_time=slot,
                    serial_number=(last or 0) + 1, idempotency_key=idempotency_key,
                )
                write_audit(request, "APPOINTMENT_BOOKED", "appointments", appointment.id,
                            new_value=AppointmentSerializer(appointment).data)
        except IntegrityError:
            if idempotency_key:
                existing = Appointment.objects.filter(idempotency_key=idempotency_key).first()
                if existing:
                    return Response(AppointmentSerializer(existing).data, status=status.HTTP_200_OK)
            return Response(
                {"detail": "This slot has just been booked. Please select another slot."},
                status=status.HTTP_409_CONFLICT)
        return Response(AppointmentSerializer(appointment).data, status=status.HTTP_201_CREATED)


class AppointmentCancelView(APIView):
    permission_classes = [role_permission(Role.PATIENT, Role.RECEPTIONIST, Role.DOCTOR, Role.ADMIN)]

    def patch(self, request, appointment_id):
        with transaction.atomic():
            appointment = get_object_or_404(
                Appointment.objects.select_for_update().select_related("patient", "doctor"),
                id=appointment_id,
            )
            if request.user.role == Role.PATIENT and appointment.patient.user_id != request.user.id:
                return Response({"detail": "You can only cancel your own appointments"},
                                status=status.HTTP_403_FORBIDDEN)
            if request.user.role == Role.DOCTOR and appointment.doctor.user_id != request.user.id:
                return Response({"detail": "You can only cancel your own appointments"},
                                status=status.HTTP_403_FORBIDDEN)
            if appointment.status == Appointment.Status.CANCELLED:
                return Response(AppointmentSerializer(appointment).data)
            if appointment.status in (Appointment.Status.IN_PROGRESS, Appointment.Status.COMPLETED):
                return Response({"detail": "This appointment cannot be cancelled now"},
                                status=status.HTTP_400_BAD_REQUEST)
            appointment.status = Appointment.Status.CANCELLED
            appointment.version += 1
            appointment.save(update_fields=["status", "version"])
            write_audit(request, "APPOINTMENT_CANCELLED", "appointments", appointment.id)
        return Response(AppointmentSerializer(appointment).data)


class CheckInView(APIView):
    permission_classes = [role_permission(Role.RECEPTIONIST, Role.ADMIN)]

    def post(self, request, appointment_id):
        with transaction.atomic():
            appointment = get_object_or_404(
                Appointment.objects.select_for_update(), id=appointment_id
            )
            if appointment.status in (Appointment.Status.CANCELLED,
                                      Appointment.Status.COMPLETED,
                                      Appointment.Status.IN_PROGRESS):
                return Response({"detail": "This appointment cannot be checked in"},
                                status=status.HTTP_400_BAD_REQUEST)
            entry, _ = QueueEntry.objects.get_or_create(
                appointment=appointment,
                defaults={"doctor": appointment.doctor, "branch": appointment.branch,
                          "queue_date": appointment.appointment_date,
                          "serial_number": appointment.serial_number},
            )
            if appointment.status == Appointment.Status.CONFIRMED:
                appointment.status = Appointment.Status.CHECKED_IN
                appointment.version += 1
                appointment.save(update_fields=["status", "version"])
                write_audit(request, "APPOINTMENT_CHECKED_IN", "appointments", appointment.id)
        entry = QueueEntry.objects.select_related("appointment__patient").get(id=entry.id)
        return Response(QueueEntrySerializer(entry).data)


def queue_payload(doctor_id, date):
    entries = QueueEntry.objects.filter(doctor_id=doctor_id, queue_date=date).select_related(
        "appointment__patient"
    )
    current = entries.filter(
        status__in=[QueueEntry.Status.CALLED, QueueEntry.Status.IN_CONSULTATION]
    ).first()
    waiting = [e for e in entries if e.status == QueueEntry.Status.WAITING]
    return {
        "doctor_id": str(doctor_id),
        "date": str(date),
        "current_serial": current.serial_number if current else None,
        "waiting_count": len(waiting),
        "next_patients": QueueEntrySerializer(waiting[:5], many=True).data,
        "entries": QueueEntrySerializer(entries, many=True).data,
    }


class QueueView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, doctor_id, date):
        get_object_or_404(Doctor, id=doctor_id)
        return Response(queue_payload(doctor_id, date))


class CallNextView(APIView):
    permission_classes = [role_permission(Role.DOCTOR, Role.RECEPTIONIST, Role.ADMIN)]

    def post(self, request, doctor_id):
        doctor = get_object_or_404(Doctor, id=doctor_id)
        if request.user.role == Role.DOCTOR and doctor.user_id != request.user.id:
            return Response({"detail": "You can only manage your own queue"},
                            status=status.HTTP_403_FORBIDDEN)
        date = request.data.get("date") or str(timezone.localdate())
        with transaction.atomic():
            entries = list(
                QueueEntry.objects.select_for_update()
                .filter(doctor=doctor, queue_date=date)
                .select_related("appointment__patient__user")
                .order_by("serial_number")
            )
            for entry in entries:
                if entry.status in (QueueEntry.Status.CALLED, QueueEntry.Status.IN_CONSULTATION):
                    entry.status = QueueEntry.Status.DONE
                    entry.completed_at = timezone.now()
                    entry.save(update_fields=["status", "completed_at"])
                    entry.appointment.status = Appointment.Status.COMPLETED
                    entry.appointment.save(update_fields=["status"])
            called = next((e for e in entries if e.status == QueueEntry.Status.WAITING), None)
            if called:
                called.status = QueueEntry.Status.CALLED
                called.called_at = timezone.now()
                called.save(update_fields=["status", "called_at"])
                called.appointment.status = Appointment.Status.IN_PROGRESS
                called.appointment.save(update_fields=["status"])
                if called.appointment.patient.user_id:
                    Notification.objects.create(
                        user_id=called.appointment.patient.user_id,
                        title="Your turn has come",
                        message=f"Serial {called.serial_number} is now being called. Please go to the doctor's room.",
                        type="QUEUE",
                    )
            write_audit(request, "QUEUE_CALL_NEXT", "queue_entries",
                        called.id if called else doctor.id)
        return Response({
            "called": QueueEntrySerializer(called).data if called else None,
            "summary": queue_payload(doctor.id, date),
        })


QUEUE_TRANSITIONS = {
    "WAITING": {"CALLED", "SKIPPED"},
    "CALLED": {"IN_CONSULTATION", "SKIPPED", "DONE"},
    "IN_CONSULTATION": {"DONE", "SKIPPED"},
    "SKIPPED": {"WAITING"},
    "DONE": set(),
}


class QueueStatusView(APIView):
    permission_classes = [role_permission(Role.DOCTOR, Role.RECEPTIONIST, Role.ADMIN)]

    def patch(self, request, entry_id):
        entry = get_object_or_404(
            QueueEntry.objects.select_related("doctor", "appointment__patient"), id=entry_id
        )
        if request.user.role == Role.DOCTOR and entry.doctor.user_id != request.user.id:
            return Response({"detail": "You can only manage your own queue"},
                            status=status.HTTP_403_FORBIDDEN)
        new_status = request.data.get("status")
        if new_status not in QUEUE_TRANSITIONS.get(entry.status, set()):
            return Response(
                {"detail": f"Cannot move queue entry from {entry.status} to {new_status}"},
                status=status.HTTP_400_BAD_REQUEST)
        entry.status = new_status
        if new_status == "CALLED":
            entry.called_at = timezone.now()
        if new_status == "DONE":
            entry.completed_at = timezone.now()
        entry.save()
        mapping = {"CALLED": "IN_PROGRESS", "IN_CONSULTATION": "IN_PROGRESS",
                   "DONE": "COMPLETED", "WAITING": "CHECKED_IN"}
        if new_status in mapping:
            entry.appointment.status = mapping[new_status]
            entry.appointment.save(update_fields=["status"])
        write_audit(request, "QUEUE_STATUS_UPDATED", "queue_entries", entry.id,
                    new_value={"status": new_status})
        return Response(QueueEntrySerializer(entry).data)


class NotificationListView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        qs = Notification.objects.filter(user=request.user)
        return Response({
            "unread_count": qs.filter(is_read=False).count(),
            "notifications": NotificationSerializer(qs[:50], many=True).data,
        })


class NotificationReadView(APIView):
    permission_classes = [IsAuthenticated]

    def patch(self, request, notification_id):
        notification = get_object_or_404(Notification, id=notification_id, user=request.user)
        notification.is_read = True
        notification.save(update_fields=["is_read"])
        return Response(NotificationSerializer(notification).data)
