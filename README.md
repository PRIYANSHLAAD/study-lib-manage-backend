# LibraryHQ API

## Render environment

Set these environment variables in the Render service dashboard. Origins must
include the scheme and must not have a trailing slash:

```text
DEBUG=False
ALLOWED_HOSTS=study-lib-manage-backend.onrender.com
CORS_ALLOWED_ORIGINS=https://study-lib-manage-front-m8be.netlify.app
CSRF_TRUSTED_ORIGINS=https://study-lib-manage-front-m8be.netlify.app
DB_NAME=your_tidb_database
DB_USER=your_tidb_user
DB_PASSWORD=<set-in-render-environment>
DB_HOST=your_tidb_host
DB_PORT=4000
DB_SSL_CA=/etc/secrets/tidb-ca.pem
```

`ALLOWED_HOSTS`, `CORS_ALLOWED_ORIGINS`, and `CSRF_TRUSTED_ORIGINS` accept
comma-separated values. For local development, add `localhost` and
`127.0.0.1` to `ALLOWED_HOSTS`, and add
`http://localhost:5500,http://127.0.0.1:5500` to both origin variables.
`django-cors-headers` is installed and `CorsMiddleware` runs before
`CommonMiddleware`, so CORS headers are included on API responses, including
error responses.

For TiDB Cloud, mount its CA certificate as a Render secret file and set
`DB_SSL_CA` to that file path. The MySQL connection verifies both the CA and
server identity when this variable is set. This selects the TiDB-compatible
Django MySQL backend; leave it unset to keep the built-in backend for local
MySQL.

Set the Render **Build Command** to `bash build.sh`; it installs dependencies,
runs `collectstatic --noinput`, applies migrations, and runs the idempotent
superuser bootstrap command. `STATIC_ROOT` is `staticfiles/`, served by
WhiteNoise.
Set the **Start Command** to `bash start.sh`; it copies any available legacy
private document files into their database records before starting Gunicorn.
The startup backfill leaves unavailable legacy files unchanged and reports
them, rather than deleting records or preventing the service from starting.
If legacy files are on a Render persistent disk, set `PRIVATE_DOCUMENT_ROOT`
to their existing mount path before deploying so the backfill can read them.

To create the first admin without Render Shell, set
`DJANGO_SUPERUSER_USERNAME`, `DJANGO_SUPERUSER_EMAIL`, and
`DJANGO_SUPERUSER_PASSWORD` in the Render environment. The build command does
nothing if any value is missing. It creates the account if needed, or resets
the matching account's password and enables `is_active`, `is_staff`, and
`is_superuser`. It never prints the password. After confirming admin login,
remove `DJANGO_SUPERUSER_PASSWORD` from Render so later builds won't reset it.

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
- Student list entries include `whatsapp_reminder_url` only when the owner has
  consent, a positive balance is due tomorrow, and the phone number is valid.
  The URL opens a prefilled WhatsApp message; the user must press Send. Store
  phone numbers in `+<country code><number>` format for `wa.me` links.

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

Run `.\.venv\Scripts\python.exe manage.py print_due_reminders` daily to print
one-time console reminders for consenting students with an unpaid balance due
the next day. See [API.md](./API.md) for the complete API reference and
reminder details.

## Private student documents

- `POST /api/student-documents/` uploads a multipart form with `student` and
  `document_type` (`passport_photo` or `government_id`) and `file`.
- Passport-size photos accept JPEG or PNG files; government IDs accept PDF,
  JPEG, or PNG. Each upload is limited to 1 MB and stored in the database.
- `GET /api/student-documents/?student=<id>` lists the authenticated owner's
  document metadata.
- `GET /api/student-documents/<id>/download/` downloads a document after
  checking ownership. New file content is stored in the database, not public
  media storage.
- Each student has one slot for each document type. Uploading that same type
  again replaces the previous file in that slot.

Legacy files are copied into the database at service startup when their
private files are still available. They are never exposed as public URLs.

## Dashboard

`GET /api/dashboard/` returns owner-scoped totals: students, tables, tables
currently free, outstanding dues for monthly cycles due today or earlier,
students with unpaid dues, and payments received in the current calendar
month. The current date and time use `TIME_ZONE` (default `Asia/Kolkata`).
