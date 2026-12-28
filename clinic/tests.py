from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta

from django.db import connection
from django.test import TransactionTestCase
from rest_framework.test import APIClient

from accounts.models import Role, User

from .models import Appointment, AuditLog, Branch, Doctor, DoctorSchedule, Patient


def next_tuesday():
    today = date.today()
    return today + timedelta(days=(1 - today.weekday()) % 7 or 7)


class HealthcareFlowTests(TransactionTestCase):
    def setUp(self):
        self.branch = Branch.objects.create(
            name="Dhanmondi", code="DHM", address="Dhaka", phone="01")
        self.users = {}
        for role in Role.values:
            self.users[role] = User.objects.create_user(
                email=f"{role.lower()}@test.health", password="Demo@1234",
                full_name=role.title(), role=role,
                branch=self.branch if role not in (Role.ADMIN, Role.PATIENT) else None,
            )
        self.doctor = Doctor.objects.create(
            user=self.users[Role.DOCTOR], specialization="Medicine",
            consultation_fee="800.00", primary_branch=self.branch)
        DoctorSchedule.objects.create(
            doctor=self.doctor, branch=self.branch, day_of_week="TUESDAY",
            start_time="10:00", end_time="14:00", slot_duration_minutes=15)
        self.patient = Patient.objects.create(
            user=self.users[Role.PATIENT], health_id="PT-2026-0001",
            full_name="Karim", phone="018")
        self.date = str(next_tuesday())

    def api_client(self, role):
        client = APIClient()
        response = client.post(
            "/api/auth/login/",
            {"email": self.users[role].email, "password": "Demo@1234"}, format="json")
        client.credentials(HTTP_AUTHORIZATION=f"Bearer {response.data['access']}")
        return client

    def book(self, key, slot="10:00"):
        return self.api_client(Role.PATIENT).post(
            "/api/appointments/",
            {"doctor_id": str(self.doctor.id), "appointment_date": self.date,
             "slot_time": slot},
            format="json", HTTP_IDEMPOTENCY_KEY=key)

    def test_concurrent_booking_only_one_wins(self):
        from rest_framework_simplejwt.tokens import RefreshToken

        token = str(RefreshToken.for_user(self.users[Role.PATIENT]).access_token)

        def attempt(key):
            client = APIClient()
            client.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")
            try:
                return client.post(
                    "/api/appointments/",
                    {"doctor_id": str(self.doctor.id),
                     "appointment_date": self.date, "slot_time": "10:00"},
                    format="json", HTTP_IDEMPOTENCY_KEY=key).status_code
            finally:
                connection.close()

        with ThreadPoolExecutor(max_workers=2) as pool:
            results = sorted(pool.map(attempt, ["key-1", "key-2"]))
        self.assertEqual(results, [201, 409])

    def test_cancel_writes_audit_log(self):
        appointment_id = self.book("key-cancel", "10:15").data["id"]
        response = self.api_client(Role.PATIENT).patch(
            f"/api/appointments/{appointment_id}/cancel/")
        self.assertEqual(response.status_code, 200)
        self.assertTrue(AuditLog.objects.filter(
            action="APPOINTMENT_CANCELLED", entity_id=appointment_id).exists())

    def test_lab_workflow_and_approval_gate(self):
        tech = self.api_client(Role.LAB_TECH)
        order = tech.post("/api/lab/orders/", {
            "patient_id": str(self.patient.id), "branch_id": str(self.branch.id),
            "test_name": "CBC", "price": "600.00"}, format="json")
        self.assertEqual(order.status_code, 201)
        order_id = order.data["id"]
        jump = tech.patch(f"/api/lab/orders/{order_id}/status/",
                          {"status": "APPROVED"}, format="json")
        self.assertEqual(jump.status_code, 400)
        tech.patch(f"/api/lab/orders/{order_id}/status/",
                   {"status": "SAMPLE_COLLECTED"}, format="json")
        tech.patch(f"/api/lab/orders/{order_id}/status/",
                   {"status": "IN_LAB_PROCESSING"}, format="json")
        tech.post(f"/api/lab/orders/{order_id}/report/",
                  {"result_data": {"hemoglobin": 13.5}}, format="json")
        patient = self.api_client(Role.PATIENT)
        self.assertEqual(patient.get(f"/api/lab/orders/{order_id}/report/").status_code, 403)
        self.assertEqual(patient.post(f"/api/lab/orders/{order_id}/approve/").status_code, 403)
        self.assertEqual(tech.post(f"/api/lab/orders/{order_id}/approve/").status_code, 403)
        pathologist = self.api_client(Role.PATHOLOGIST)
        self.assertEqual(
            pathologist.post(f"/api/lab/orders/{order_id}/approve/").status_code, 200)
        self.assertEqual(patient.get(f"/api/lab/orders/{order_id}/report/").status_code, 200)
        self.assertTrue(AuditLog.objects.filter(action="LAB_REPORT_APPROVED").exists())
