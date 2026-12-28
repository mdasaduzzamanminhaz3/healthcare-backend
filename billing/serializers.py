from decimal import Decimal

from rest_framework import serializers

from .models import Invoice, Transaction


def invoice_totals(invoice):
    totals = {"PAYMENT": Decimal("0"), "DISCOUNT": Decimal("0"), "REFUND": Decimal("0")}
    for txn in invoice.transactions.all():
        totals[txn.type] += txn.amount
    due = invoice.total_amount - totals["DISCOUNT"] - (totals["PAYMENT"] - totals["REFUND"])
    return {
        "total_amount": str(invoice.total_amount),
        "paid_amount": str(totals["PAYMENT"]),
        "discount_amount": str(totals["DISCOUNT"]),
        "refunded_amount": str(totals["REFUND"]),
        "due_amount": str(due),
    }


class TransactionSerializer(serializers.ModelSerializer):
    class Meta:
        model = Transaction
        fields = "__all__"


class InvoiceSerializer(serializers.ModelSerializer):
    patient_name = serializers.CharField(source="patient.full_name")
    health_id = serializers.CharField(source="patient.health_id")
    branch_name = serializers.CharField(source="branch.name")
    totals = serializers.SerializerMethodField()

    class Meta:
        model = Invoice
        fields = ["id", "patient", "patient_name", "health_id", "branch", "branch_name",
                  "total_amount", "status", "totals", "created_at"]

    def get_totals(self, obj):
        return invoice_totals(obj)
