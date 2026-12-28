from django.core.management.base import BaseCommand

from accounts.models import Role, User
from clinic.models import Branch, Doctor, DoctorSchedule, Patient

DEMO_PASSWORD = "Demo@1234"
USERS = [
    ("admin@demo.health", "System Admin", Role.ADMIN, None),
    ("reception@demo.health", "Nadia Reception", Role.RECEPTIONIST, "DHM"),
    ("labtech@demo.health", "Tariq Lab Tech", Role.LAB_TECH, "DHM"),
    ("pathologist@demo.health", "Dr. Farhana Pathologist", Role.PATHOLOGIST, "DHM"),
    ("doctor@demo.health", "Dr. Rafiq Medicine", Role.DOCTOR, "DHM"),
    ("patient@demo.health", "Karim Patient", Role.PATIENT, None),
]


class Command(BaseCommand):
    help = "Create demo branches, users, doctor schedule and patient"

    def handle(self, *args, **options):
        dhm, _ = Branch.objects.get_or_create(
            code="DHM",
            defaults={"name": "Dhanmondi Diagnostic Center",
                      "address": "House 12, Road 5, Dhanmondi, Dhaka",
                      "phone": "+8801700000001"},
        )
        Branch.objects.get_or_create(
            code="UTR",
            defaults={"name": "Uttara Branch Center",
                      "address": "Sector 7, Road 11, Uttara, Dhaka",
                      "phone": "+8801700000002"},
        )
        users = {}
        for email, name, role, branch_code in USERS:
            branch = dhm if branch_code else None
            user, created = User.objects.get_or_create(
                email=email,
                defaults={"full_name": name, "role": role, "branch": branch,
                          "is_staff": role == Role.ADMIN},
            )
            if created:
                user.set_password(DEMO_PASSWORD)
                user.save()
            users[role] = user
            self.stdout.write(f"{email} / {DEMO_PASSWORD} ({role})")

        doctor, _ = Doctor.objects.get_or_create(
            user=users[Role.DOCTOR],
            defaults={"specialization": "Internal Medicine",
                      "consultation_fee": "800.00", "primary_branch": dhm},
        )
        DoctorSchedule.objects.get_or_create(
            doctor=doctor, branch=dhm, day_of_week="TUESDAY",
            defaults={"start_time": "10:00", "end_time": "14:00",
                      "slot_duration_minutes": 15, "is_available": True},
        )
        Patient.objects.get_or_create(
            health_id="PT-2026-0001",
            defaults={"user": users[Role.PATIENT], "full_name": "Karim Patient",
                      "phone": "+8801800000099", "date_of_birth": "1995-04-12",
                      "gender": "MALE", "blood_group": "O+"},
        )
        self.stdout.write(self.style.SUCCESS("Demo data ready"))
