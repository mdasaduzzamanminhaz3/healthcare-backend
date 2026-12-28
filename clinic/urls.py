from django.urls import path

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
]
