from django.urls import path

from .views import ApproveReportView, LabOrderStatusView, LabOrderView, LabReportView

urlpatterns = [
    path("orders/", LabOrderView.as_view()),
    path("orders/<uuid:order_id>/status/", LabOrderStatusView.as_view()),
    path("orders/<uuid:order_id>/report/", LabReportView.as_view()),
    path("orders/<uuid:order_id>/approve/", ApproveReportView.as_view()),
]
