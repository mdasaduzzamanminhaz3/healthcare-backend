from django.urls import path

from .views import BillingSummaryView, InvoiceDetailView, InvoiceView, TransactionView

urlpatterns = [
    path("invoices/", InvoiceView.as_view()),
    path("invoices/<uuid:invoice_id>/", InvoiceDetailView.as_view()),
    path("invoices/<uuid:invoice_id>/transactions/", TransactionView.as_view()),
    path("summary/", BillingSummaryView.as_view()),
]
