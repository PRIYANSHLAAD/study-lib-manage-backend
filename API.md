# LibraryHQ API Reference

## Base URL and authentication

All API paths below are relative to `http://127.0.0.1:8000`. Start the local
server with:

```powershell
.\.venv\Scripts\python.exe manage.py runserver
```

Owner accounts are submitted through `POST /api/auth/signup/` and are pending
until a superuser reviews the application in Django admin (`/admin/`). Existing
non-superuser accounts are grandfathered as approved for their requested
12-month period by the owner-account migration.

Owner signup uses `multipart/form-data`. Repeat the `documents` field for each
file (1 to 5 files). For example:

```http
POST /api/auth/signup/
Content-Type: multipart/form-data

full_name=Priya Owner
phone=+919876543210
email=priya@example.com
password=<password>
library_name=North Study Room
library_address=12 Main Road, Pune
requested_lease_months=6
documents=<PDF, JPEG, or PNG file>
```

Documents are limited to 1 MB each. File content is checked against its
extension. Passwords must satisfy the configured Django password validators.
The response includes the generated `username`, profile, private document
metadata, and a pending-review message. Document bytes are stored in the
database, and it does not issue a token.

Only owners with `approved` status and a subscription period that has not
expired may log in or use an existing token. Pending, rejected, suspended, and
expired accounts are blocked. Token status and subscription expiry are
re-checked on every authenticated API request, so changing an account's status
or letting its period expire also blocks previously issued tokens.

Log in with the generated username and password:

```http
POST /api/auth/login/
Content-Type: application/json

{"username": "owner", "password": "your-password"}
```

Response:

```json
{"token": "your-token"}
```

Send it as `Authorization: Token your-token`. Each owner can access only their
own students, tables, bookings, payments, documents, and dashboard data.
Requests and responses use JSON unless the document upload endpoint is used.
Dates use `YYYY-MM-DD`; times use `HH:MM`. Decimal values are returned as
strings. List endpoints return arrays and are not paginated.

An unauthenticated request returns `401 Unauthorized`. Invalid input returns
`400 Bad Request` with errors keyed by field. A detail request for another
owner's record returns `404 Not Found`.

## Owner profile and documents

| Method | Path | Description |
| --- | --- | --- |
| `GET` | `/api/owner/profile/` | View the authenticated owner's profile and subscription status |
| `GET` | `/api/owner/documents/` | List the authenticated owner's document metadata |
| `POST` | `/api/owner/documents/` | Upload an additional private owner document |
| `GET` | `/api/owner/documents/{id}/` | View document metadata |
| `GET` | `/api/owner/documents/{id}/download/` | Download the owner's own document |

Owner profile fields include the owner and library details, account status,
requested lease months, and subscription start/end dates. Document uploads use
`multipart/form-data` with a `file` field. Only PDF, JPEG, or PNG files up to
1 MB are accepted. Document bytes are stored in the database and
are available only through the authenticated owner download route or secure
superuser admin download. Owners cannot access another owner's profile or
documents.

## Owner subscription payments and review

There is no online payment gateway or owner payment API. Subscription payments
are paid physically and recorded only by a superuser in Django admin. The
`OwnerPayment` admin form records owner, months, payment date, and receipt
number; the backend calculates the amount as **Rs 2,000 × months**. Payment
period dates are calculated by the backend and cannot be manually set.

The superuser reviews owner profiles using the separate **Approve selected
owners** admin action. Approval is skipped unless at least one payment has been
recorded. The first paid period starts on the approval date. For an active
subscription, renewal starts the day after the current inclusive period end;
if the subscription has expired, renewal starts today. Each end date is
calculated from the subscription's original start date with `relativedelta`,
so month-end dates do not drift over consecutive renewals.

Reject and suspend are separate superuser admin actions. Only a superuser can
view owner profiles and documents, change owner review status, download owner
documents through admin, or record subscription payments. The owner status
field itself is read-only in the admin form so approval cannot bypass its
payment-gated action.

## Students

All student routes require authentication.

| Method | Path | Description |
| --- | --- | --- |
| `GET` | `/api/students/` | List the owner's students |
| `POST` | `/api/students/` | Create a student |
| `GET` | `/api/students/{id}/` | View one student |
| `PUT`, `PATCH` | `/api/students/{id}/` | Replace or partially edit a student |
| `GET` | `/api/students/{id}/billing/` | View upcoming/unpaid billing cycles |

Create a student:

```json
{
  "name": "Asha Patel",
  "phone": "+919876543210",
  "joining_date": "2026-01-31",
  "whatsapp_consent": true,
  "paid_hours_per_day": "6.00",
  "monthly_fee": "1000.00"
}
```

`name`, `phone`, and `joining_date` are required. `whatsapp_consent` defaults
to `false`; `paid_hours_per_day` and `monthly_fee` are optional. Search list
results by name or phone with `GET /api/students/?search=asha`.
Student list entries include `whatsapp_reminder_url` only when the student
consented, has a positive balance due tomorrow, and has a usable phone number.
The link opens a prefilled WhatsApp message; it never sends automatically.
Store phone numbers with an international country code for `wa.me` links.

Student deletion is not exposed. The joining date and monthly fee cannot be
changed after a payment has been recorded.

Billing accepts an optional `months` query parameter from 1 through 36; it
defaults to 12:

```http
GET /api/students/42/billing/?months=6
```

The response includes `student`, `monthly_fee`, `next_due_date`, and `cycles`.
Each cycle contains `due_date`, `due_amount`, `paid_amount`, `balance`, and a
status: `paid`, `upcoming`, `due`, `overdue`, `partially_paid`,
`partially_paid_overdue`, or `fee_not_set`.

The first monthly due date is one month after joining. Subsequent due dates
use the original joining day; short months clamp to their last day without
shifting later months (a January 31 joining date gives February 28/29, then
March 31).

## Tables

| Method | Path | Description |
| --- | --- | --- |
| `GET` | `/api/tables/` | List the owner's tables |
| `POST` | `/api/tables/` | Add a table |
| `GET` | `/api/tables/{id}/` | View a table |
| `PUT`, `PATCH` | `/api/tables/{id}/` | Edit a table |
| `DELETE` | `/api/tables/{id}/` | Delete a table if it has no bookings |

Create or edit with:

```json
{"table_number": 12}
```

Table numbers must be positive and unique within an owner's library.

## Bookings

| Method | Path | Description |
| --- | --- | --- |
| `GET` | `/api/bookings/` | List the owner's bookings |
| `POST` | `/api/bookings/` | Create a booking |
| `GET` | `/api/bookings/{id}/` | View a booking |
| `PUT`, `PATCH` | `/api/bookings/{id}/` | Edit a booking |
| `DELETE` | `/api/bookings/{id}/` | Cancel a booking |

A timed booking requires an owner-owned student, table, date, start time, and
duration:

```json
{
  "student": 42,
  "table": 12,
  "booking_date": "2026-12-28",
  "start_time": "09:00",
  "duration_hours": "2.00"
}
```

The student must have `paid_hours_per_day` set. Bookings cannot exceed that
student's total daily paid hours or overlap another booking on the same table.
Back-to-back bookings are allowed. Timed bookings must end on the same date.

A full-day booking uses `full_day: true` and omits `start_time` and
`duration_hours`. To reserve a specific table, send `table_reserved: true`
and `table`. Otherwise the API randomly assigns an available table. The
assigned table is unavailable for the entire date, and the full-day booking
uses the student's full daily paid-hours allowance.

## Payments

| Method | Path | Description |
| --- | --- | --- |
| `GET` | `/api/payments/` | List the owner's payment history |
| `GET` | `/api/payments/?student={id}` | Filter history by student |
| `POST` | `/api/payments/` | Record a payment |
| `GET` | `/api/payments/{id}/` | View one payment |

Record a payment:

```json
{
  "student": 42,
  "amount": "400.00",
  "paid_on": "2026-02-01",
  "due_date": "2026-02-28"
}
```

`paid_on` is optional and defaults to the current local date. The student must
have a `monthly_fee`. `due_date` must be one of the monthly dates calculated
from the student's joining date. Partial payments are allowed, but a payment
cannot exceed the remaining balance for that cycle. Payments are
read-only after creation.

## Private student documents

| Method | Path | Description |
| --- | --- | --- |
| `GET` | `/api/student-documents/` | List the owner's document metadata |
| `GET` | `/api/student-documents/?student={id}` | Filter by student |
| `POST` | `/api/student-documents/` | Upload or replace a document slot |
| `GET` | `/api/student-documents/{id}/` | View document metadata |
| `GET` | `/api/student-documents/{id}/download/` | Download after owner check |

Upload as `multipart/form-data` with fields `student`, `document_type`, and
`file`. Allowed types are:

| `document_type` | Accepted formats |
| --- | --- |
| `passport_photo` | JPEG or PNG |
| `government_id` | PDF, JPEG, or PNG |

Files must be no larger than 1 MB. Each student has one slot per document
type; uploading the same type again replaces its file. File bytes are stored
in the database and are available only via the authenticated download
endpoint. The upload response contains metadata, not a public file URL.
Existing private-filesystem documents are copied into the database at service
startup when their files remain available.

## Dashboard

```http
GET /api/dashboard/
```

Returns owner-scoped totals:

```json
{
  "as_of": "2026-12-27",
  "total_students": 24,
  "total_tables": 30,
  "free_seats": 8,
  "outstanding_dues": "2500.00",
  "students_with_dues": 3,
  "monthly_collection": "12000.00",
  "collection_month": "2026-12"
}
```

`free_seats` counts tables unoccupied at the current time, using `TIME_ZONE`
(default `Asia/Kolkata`). `outstanding_dues` sums balances on billing cycles
due today or earlier. `monthly_collection` sums payments received this
calendar month through today.

## Daily due reminders

The student list provides a WhatsApp reminder link for each consenting student
with an unpaid balance due tomorrow. The link opens a prefilled message and
requires the user to press Send. No message is sent automatically.

The management command can also print a daily console reminder list:

```powershell
.\.venv\Scripts\python.exe manage.py print_due_reminders
```

The command prints a reminder for each student who has `whatsapp_consent:
true`, a monthly fee with a remaining balance, and a billing cycle due the
following local date. A database log uniquely records each student and due
date, so rerunning the command does not print that reminder twice. Schedule
the command daily with Windows Task Scheduler or the operating system's
equivalent.
