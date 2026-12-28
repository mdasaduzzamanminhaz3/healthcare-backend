from decimal import Decimal

from django.db import transaction
from django.shortcuts import get_object_or_404
from rest_framework import serializers, status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.models import Role
from accounts.permissions import role_permission
from clinic.audit import write_audit
from clinic.models import Branch, Patient

from .models import Invoice, Transaction
from .serializers import InvoiceSerializer, TransactionSerializer, invoice_totals


class CreateInvoiceSerializer(serializers.Serializer):
    patient_id = serializers.UUIDField()
    branch_id = serializers.UUIDField()
    total_amount = serializers.DecimalField(max_digits=12, decimal_places=2, min_value=Decimal("0.01"))


class InvoiceView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        qs = Invoice.objects.select_related("patient", "branch").prefetch_related("transactions")
        if request.user.role == Role.PATIENT:
            qs = qs.filter(patient__user=request.user)
        if request.query_params.get("status"):
            qs = qs.filter(status=request.query_params["status"])
        if request.query_params.get("branch_id"):
            qs = qs.filter(branch_id=request.query_params["branch_id"])
        return Response(InvoiceSerializer(qs, many=True).data)

    def post(self, request):
        if request.user.role not in (Role.RECEPTIONIST, Role.ADMIN):
            return Response({"detail": "You cannot create invoices"},
                            status=status.HTTP_403_FORBIDDEN)
        serializer = CreateInvoiceSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        invoice = Invoice.objects.create(
            patient=get_object_or_404(Patient, id=data["patient_id"]),
            branch=get_object_or_404(Branch, id=data["branch_id"]),
            total_amount=data["total_amount"],
        )
        write_audit(request, "INVOICE_CREATED", "invoices", invoice.id)
        return Response(InvoiceSerializer(invoice).data, status=status.HTTP_201_CREATED)


class InvoiceDetailView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, invoice_id):
        invoice = get_object_or_404(
            Invoice.objects.select_related("patient", "branch").prefetch_related("transactions"),
            id=invoice_id,
        )
        if request.user.role == Role.PATIENT and invoice.patient.user_id != request.user.id:
            return Response({"detail": "You can only view your own invoices"},
                            status=status.HTTP_403_FORBIDDEN)
        return Response({
            "invoice": InvoiceSerializer(invoice).data,
            "transactions": TransactionSerializer(invoice.transactions.all(), many=True).data,
        })


class AddTransactionSerializer(serializers.Serializer):
    type = serializers.ChoiceField(choices=Transaction.Type.choices)
    amount = serializers.DecimalField(max_digits=12, decimal_places=2, min_value=Decimal("0.01"))
    payment_method = serializers.CharField(max_length=30)
    notes = serializers.CharField(required=False, allow_blank=True, default="")


class TransactionView(APIView):
    permission_classes = [role_permission(Role.RECEPTIONIST, Role.ADMIN)]

    def post(self, request, invoice_id):
        serializer = AddTransactionSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        with transaction.atomic():
            invoice = get_object_or_404(
                Invoice.objects.select_for_update().prefetch_related("transactions"),
                id=invoice_id,
            )
            totals = invoice_totals(invoice)
            due = Decimal(totals["due_amount"])
            net_paid = Decimal(totals["paid_amount"]) - Decimal(totals["refunded_amount"])
            if data["type"] in ("PAYMENT", "DISCOUNT") and data["amount"] > due:
                return Response({"detail": f"Amount exceeds the due amount of {due}"},
                                status=status.HTTP_400_BAD_REQUEST)
            if data["type"] == "REFUND" and data["amount"] > net_paid:
                return Response({"detail": f"Refund exceeds the amount actually paid ({net_paid})"},
                                status=status.HTTP_400_BAD_REQUEST)
            txn = Transaction.objects.create(
                invoice=invoice, type=data["type"], amount=data["amount"],
                payment_method=data["payment_method"], recorded_by=request.user,
                notes=data["notes"],
            )
            invoice.refresh_from_db()
            new_totals = invoice_totals(
                Invoice.objects.prefetch_related("transactions").get(id=invoice.id)
            )
            new_due = Decimal(new_totals["due_amount"])
            new_net = Decimal(new_totals["paid_amount"]) - Decimal(new_totals["refunded_amount"])
            if Decimal(new_totals["refunded_amount"]) > 0 and new_net <= 0 and new_due > 0:
                invoice.status = Invoice.Status.REFUNDED
            elif new_due <= 0:
                invoice.status = Invoice.Status.PAID
            elif new_net > 0 or Decimal(new_totals["discount_amount"]) > 0:
                invoice.status = Invoice.Status.PARTIAL
            else:
                invoice.status = Invoice.Status.UNPAID
            invoice.save(update_fields=["status"])
            write_audit(request, "TRANSACTION_RECORDED", "transactions", txn.id,
                        new_value={"invoice_id": str(invoice.id), "type": txn.type,
                                   "amount": str(txn.amount), "invoice_status": invoice.status})
        return Response({"invoice": InvoiceSerializer(invoice).data,
                         "transaction": TransactionSerializer(txn).data},
                        status=status.HTTP_201_CREATED)


def billing_summary():
    branches = []
    for branch in Branch.objects.all():
        invoices = branch.invoices.prefetch_related("transactions")
        billed = sum((i.total_amount for i in invoices), Decimal("0"))
        collected = Decimal("0")
        discount = Decimal("0")
        for invoice in invoices:
            totals = invoice_totals(invoice)
            collected += Decimal(totals["paid_amount"]) - Decimal(totals["refunded_amount"])
            discount += Decimal(totals["discount_amount"])
        branches.append({
            "branch_id": str(branch.id), "branch_name": branch.name,
            "branch_code": branch.code, "invoice_count": invoices.count(),
            "billed_amount": str(billed), "collected_amount": str(collected),
            "discount_amount": str(discount),
            "due_amount": str(billed - discount - collected),
        })
    totals = {
        key: str(sum((Decimal(b[key]) for b in branches), Decimal("0")))
        for key in ("billed_amount", "collected_amount", "discount_amount", "due_amount")
    }
    totals["invoice_count"] = sum(b["invoice_count"] for b in branches)
    return {"totals": totals, "branches": branches}


class BillingSummaryView(APIView):
    permission_classes = [role_permission(Role.ADMIN, Role.RECEPTIONIST)]

    def get(self, request):
        return Response(billing_summary())
