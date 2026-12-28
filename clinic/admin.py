from django.contrib import admin

from .models import (
    Appointment,
    AuditLog,
    Branch,
    Doctor,
    DoctorSchedule,
    Notification,
    Patient,
    QueueEntry,
)

admin.site.register([Branch, Patient, Doctor, DoctorSchedule, Appointment, QueueEntry, Notification])
admin.site.register(AuditLog)
