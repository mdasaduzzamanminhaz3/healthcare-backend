from django.urls import path

from .admin_views import AnalyticsView, AuditLogView

urlpatterns = [
    path("analytics/", AnalyticsView.as_view()),
    path("audit-logs/", AuditLogView.as_view()),
]
