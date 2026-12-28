# Healthcare & Diagnostic Center — Backend

Multi-branch healthcare and diagnostic center management API built with
Django, Django REST Framework, Simple JWT and PostgreSQL (Supabase).

## Features

- Role-based access for patient, doctor, receptionist, lab tech, pathologist and admin
- Unified patient profile with one Health ID across all branches
- Appointment booking with double-booking prevention, serial numbers and idempotency keys
- Doctor queue with check-in and call-next (poll the queue endpoint for updates)
- Diagnostic lab workflow with a strict status flow, pathologist approval gate and report versioning
- Append-only billing ledger with partial payments, discounts and refunds
- Admin analytics and an append-only audit log
- Swagger documentation at `/api/docs/`

## Setup

```bash
python -m venv .venv
.venv\Scripts\activate        # Windows
pip install -r requirements.txt
copy .env.example .env        # set DATABASE_URL to your Supabase PostgreSQL URL
python manage.py migrate
python manage.py seed_demo
python manage.py runserver
```

Without `DATABASE_URL` the project falls back to a local SQLite database,
which is handy for quick local testing.

## Demo accounts

All demo accounts use the password `Demo@1234`.

| Email | Role |
| --- | --- |
| admin@demo.health | ADMIN |
| reception@demo.health | RECEPTIONIST |
| labtech@demo.health | LAB_TECH |
| pathologist@demo.health | PATHOLOGIST |
| doctor@demo.health | DOCTOR |
| patient@demo.health | PATIENT |

## Tests

```bash
python manage.py test
```

The tests cover concurrent appointment booking (one 201, one 409),
audit-log creation on cancellation, the lab status flow, and the report
approval gate (403 before approval, 200 after).

## API overview

- `POST /api/auth/register/`, `POST /api/auth/login/`, `POST /api/auth/refresh/`, `GET /api/auth/me/`
- `GET /api/branches/`, `GET /api/doctors/`, `GET /api/doctors/{id}/slots/?date=YYYY-MM-DD`
- `GET /api/patients/search/?q=`, `GET /api/patients/{id}/history/`, `PATCH /api/patients/{id}/`
- `POST /api/appointments/` (send an `Idempotency-Key` header), `GET /api/appointments/`,
  `PATCH /api/appointments/{id}/cancel/`
- `POST /api/queue/check-in/{appointment_id}/`, `GET /api/queue/{doctor_id}/{date}/`,
  `POST /api/queue/{doctor_id}/call-next/`
- `GET /api/notifications/`, `PATCH /api/notifications/{id}/read/`
- `POST /api/lab/orders/`, `PATCH /api/lab/orders/{id}/status/`,
  `POST /api/lab/orders/{id}/report/`, `POST /api/lab/orders/{id}/approve/`,
  `GET /api/lab/orders/{id}/report/`
- `POST /api/billing/invoices/`, `POST /api/billing/invoices/{id}/transactions/`,
  `GET /api/billing/summary/`
- `GET /api/admin/analytics/`, `GET /api/admin/audit-logs/`

## Database ERD

![ERD](docs/erd.svg)

Editable source: [docs/erd.excalidraw](docs/erd.excalidraw) (open it in Excalidraw).
