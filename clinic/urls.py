from django.urls import path

from .appointment_views import (
    AppointmentCancelView,
    AppointmentView,
    CallNextView,
    CheckInView,
    NotificationListView,
    NotificationReadView,
    QueueStatusView,
    QueueView,
)
from .views import (
    BranchListView,
    DoctorListView,
    DoctorScheduleView,
    DoctorSlotsView,
    PatientHistoryView,
    PatientSearchView,
    PatientUpdateView,
)

urlpatterns = [
    path("branches/", BranchListView.as_view()),
    path("doctors/", DoctorListView.as_view()),
    path("doctors/<uuid:doctor_id>/slots/", DoctorSlotsView.as_view()),
    path("doctors/<uuid:doctor_id>/schedule/", DoctorScheduleView.as_view()),
    path("patients/search/", PatientSearchView.as_view()),
    path("patients/<uuid:patient_id>/history/", PatientHistoryView.as_view()),
    path("patients/<uuid:patient_id>/", PatientUpdateView.as_view()),
    path("appointments/", AppointmentView.as_view()),
    path("appointments/<uuid:appointment_id>/cancel/", AppointmentCancelView.as_view()),
    path("queue/check-in/<uuid:appointment_id>/", CheckInView.as_view()),
    path("queue/<uuid:doctor_id>/call-next/", CallNextView.as_view()),
    path("queue/<uuid:doctor_id>/<str:date>/", QueueView.as_view()),
    path("queue/<uuid:entry_id>/status/", QueueStatusView.as_view()),
    path("notifications/", NotificationListView.as_view()),
    path("notifications/<uuid:notification_id>/read/", NotificationReadView.as_view()),
]
