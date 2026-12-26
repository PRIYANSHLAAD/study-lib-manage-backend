# Study Library API

## Owner authentication

Create owner accounts through Django admin or `createsuperuser`. Owners log in
with their username and password:

```http
POST /api/auth/login/
Content-Type: application/json

{"username": "owner", "password": "your-password"}
```

The response contains a token. Send it on authenticated API requests as
`Authorization: Token <token>`. DRF endpoints require authentication by
default.

## Owner-scoped features

Every owner-owned model should inherit `common.models.OwnerScopedModel`, and
its CRUD API should inherit `common.viewsets.OwnerScopedModelViewSet`. This
filters reads and object lookups to the authenticated owner and assigns the
owner from the request on creation; never accept an owner ID from API input.
Custom API views that access owner-owned data must apply the same owner filter.

## Students API

All student endpoints require `Authorization: Token <token>`.

- `GET /api/students/` lists the authenticated owner's students.
- `POST /api/students/` adds a student with `name`, `phone`, `joining_date`
  (`YYYY-MM-DD`), optional `whatsapp_consent` (defaults to `false`), and
  optional `paid_hours_per_day` and `monthly_fee`.
- `GET /api/students/<id>/` views one of that owner's students.
- `PUT` or `PATCH /api/students/<id>/` edits one of that owner's students.
- Add `?search=<text>` to the list endpoint to search names and phone numbers.

Student deletion is not exposed by this API.

## Tables and bookings API

All routes require `Authorization: Token <token>` and only access the
authenticated owner's students, tables, and bookings.

- `GET` and `POST /api/tables/` list and add tables using `table_number`.
- `GET`, `PUT`, `PATCH`, and `DELETE /api/tables/<id>/` manage an owner's
  table. Table numbers must be unique within that owner's library.
- `GET` and `POST /api/bookings/` list and create bookings.
- `GET`, `PUT`, `PATCH`, and `DELETE /api/bookings/<id>/` manage an owner's
  bookings.

A timed booking accepts `student`, `table`, `booking_date` (`YYYY-MM-DD`),
`start_time` (`HH:MM`), and `duration_hours`. The student must have
`paid_hours_per_day` set. Total booked time for a student cannot exceed that
daily allowance; bookings on one table cannot overlap. A booking ending at
the exact start of another is allowed.

A full-day booking uses `student`, `booking_date`, and `full_day: true`, with
no `start_time` or `duration_hours`. Set `table_reserved: true` and provide a
`table` to reserve a specific table. Otherwise, the API randomly assigns an
available table. In either case the assigned table is blocked for the entire
date, and the full-day booking uses the student's entire paid-hours allowance
for that date.

## Payments and monthly dues

- Set a student's `monthly_fee` through `POST` or `PATCH /api/students/`.
- `POST /api/payments/` records a payment with `student`, `amount`, and
  `due_date`; `paid_on` is optional and defaults to today.
- `GET /api/payments/?student=<id>` shows that owner's payment history for the
  student. Payment records are read-only after creation.
- `GET /api/students/<id>/billing/` returns the next unpaid due date and up to
  36 monthly due cycles (`?months=12` by default), including amount paid,
  balance, and status.

The first due date is one month after joining. Later dates use the original
joining day; if a month is shorter, its last day is used for that month (for
example, a January 31 join date gives February 28 or 29, then March 31).
Partial payments are allowed, but payments cannot exceed the monthly fee for
their due cycle. To preserve existing payment history and balances, the
monthly fee and joining date cannot be changed after payments have been
recorded. Payment due dates must match a date calculated from the student's
joining date.
