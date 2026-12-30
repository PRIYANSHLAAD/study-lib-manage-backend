from datetime import date
from decimal import Decimal
from io import StringIO
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import TestCase
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APIClient

from payments.models import DueReminderLog, Payment
from students.billing import build_billing_summary, monthly_due_date
from students.models import Student


class MonthlyDueDateTests(TestCase):
    def test_short_month_clamps_date_without_shifting_future_cycles(self):
        joining_date = date(2026, 1, 31)

        self.assertEqual(monthly_due_date(joining_date, 1), date(2026, 2, 28))
        self.assertEqual(monthly_due_date(joining_date, 2), date(2026, 3, 31))

    def test_leap_year_february_uses_february_29(self):
        self.assertEqual(
            monthly_due_date(date(2024, 1, 31), 1),
            date(2024, 2, 29),
        )

    def test_billing_summary_finds_oldest_unpaid_cycle_and_balance(self):
        user = get_user_model().objects.create_user(username='owner')
        student = Student.objects.create(
            owner=user,
            name='Mina',
            phone='1234567890',
            joining_date=date(2026, 1, 31),
            monthly_fee=Decimal('1000.00'),
        )
        Payment.objects.create(
            owner=user,
            student=student,
            amount=Decimal('1000.00'),
            paid_on=date(2026, 2, 1),
            due_date=date(2026, 2, 28),
        )
        Payment.objects.create(
            owner=user,
            student=student,
            amount=Decimal('400.00'),
            paid_on=date(2026, 3, 1),
            due_date=date(2026, 3, 31),
        )

        summary = build_billing_summary(
            student,
            months=2,
            as_of=date(2026, 4, 1),
        )

        self.assertEqual(summary['next_due_date'], '2026-03-31')
        self.assertEqual(summary['cycles'][0]['status'], 'partially_paid_overdue')
        self.assertEqual(summary['cycles'][0]['balance'], '600.00')


class PaymentAPITests(TestCase):
    def setUp(self):
        user_model = get_user_model()
        self.owner = user_model.objects.create_user(username='owner')
        self.other_owner = user_model.objects.create_user(username='other-owner')
        self.student = self.create_student(self.owner, 'Mina', '1000.00')
        self.other_student = self.create_student(
            self.other_owner,
            'Other',
            '1000.00',
        )
        self.client = APIClient()
        self.client.force_authenticate(user=self.owner)
        self.payments_url = reverse('payment-list')

    @staticmethod
    def create_student(owner, name, monthly_fee):
        return Student.objects.create(
            owner=owner,
            name=name,
            phone='1234567890',
            joining_date=date(2026, 1, 31),
            monthly_fee=Decimal(monthly_fee),
        )

    def payment_payload(self, **overrides):
        payload = {
            'student': self.student.pk,
            'amount': '400.00',
            'paid_on': '2026-02-01',
            'due_date': '2026-02-28',
        }
        payload.update(overrides)
        return payload

    def test_multiple_partial_payments_are_recorded_in_history(self):
        first = self.client.post(
            self.payments_url,
            self.payment_payload(),
            format='json',
        )
        second = self.client.post(
            self.payments_url,
            self.payment_payload(amount='600.00'),
            format='json',
        )
        history = self.client.get(
            self.payments_url,
            {'student': self.student.pk},
        )

        self.assertEqual(first.status_code, status.HTTP_201_CREATED)
        self.assertEqual(second.status_code, status.HTTP_201_CREATED)
        self.assertEqual(len(history.data), 2)

    def test_payment_cannot_exceed_monthly_due_balance(self):
        response = self.client.post(
            self.payments_url,
            self.payment_payload(amount='1000.01'),
            format='json',
        )

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_payment_due_date_must_match_joining_date_cycle(self):
        response = self.client.post(
            self.payments_url,
            self.payment_payload(due_date='2026-03-30'),
            format='json',
        )

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_owner_cannot_record_payment_for_another_owners_student(self):
        response = self.client.post(
            self.payments_url,
            self.payment_payload(student=self.other_student.pk),
            format='json',
        )

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_payment_history_is_owner_scoped(self):
        Payment.objects.create(
            owner=self.other_owner,
            student=self.other_student,
            amount=Decimal('500.00'),
            paid_on=date(2026, 2, 1),
            due_date=date(2026, 2, 28),
        )

        response = self.client.get(self.payments_url)

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data, [])

    def test_payment_endpoint_requires_authentication(self):
        response = APIClient().get(self.payments_url)

        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_payment_requires_student_monthly_fee(self):
        student_without_fee = self.create_student(
            self.owner,
            'No fee',
            '1000.00',
        )
        student_without_fee.monthly_fee = None
        student_without_fee.save()

        response = self.client.post(
            self.payments_url,
            self.payment_payload(student=student_without_fee.pk),
            format='json',
        )

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_owner_can_get_their_student_billing_summary(self):
        response = self.client.get(
            reverse('student-billing', args=[self.student.pk]),
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data['monthly_fee'], '1000.00')
        self.assertIn('next_due_date', response.data)

    def test_monthly_fee_cannot_change_after_payment_history_exists(self):
        created = self.client.post(
            self.payments_url,
            self.payment_payload(amount='400.00'),
            format='json',
        )

        response = self.client.patch(
            reverse('student-detail', args=[self.student.pk]),
            {'monthly_fee': '1200.00'},
            format='json',
        )

        self.assertEqual(created.status_code, status.HTTP_201_CREATED)
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_joining_date_cannot_change_after_payment_history_exists(self):
        created = self.client.post(
            self.payments_url,
            self.payment_payload(amount='400.00'),
            format='json',
        )

        response = self.client.patch(
            reverse('student-detail', args=[self.student.pk]),
            {'joining_date': '2026-02-01'},
            format='json',
        )

        self.assertEqual(created.status_code, status.HTTP_201_CREATED)
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_owner_cannot_get_another_owners_billing_summary(self):
        response = self.client.get(
            reverse('student-billing', args=[self.other_student.pk]),
        )

        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)


class DueReminderCommandTests(TestCase):
    def setUp(self):
        self.owner = get_user_model().objects.create_user(username='owner')
        self.due_date = date(2026, 4, 15)

    def create_student(
        self,
        name,
        *,
        consent=True,
        joining_date=date(2026, 1, 15),
        fee='1000.00',
    ):
        return Student.objects.create(
            owner=self.owner,
            name=name,
            phone='1234567890',
            joining_date=joining_date,
            whatsapp_consent=consent,
            monthly_fee=Decimal(fee) if fee is not None else None,
        )

    def add_payment(self, student, amount):
        return Payment.objects.create(
            owner=self.owner,
            student=student,
            amount=Decimal(amount),
            paid_on=date(2026, 4, 10),
            due_date=self.due_date,
        )

    @patch(
        'payments.management.commands.print_due_reminders.timezone.localdate',
        return_value=date(2026, 4, 14),
    )
    def test_prints_only_consenting_unpaid_students_and_never_twice(self, _today):
        partial = self.create_student('Partial payment')
        self.add_payment(partial, '250.00')
        paid = self.create_student('Fully paid')
        self.add_payment(paid, '1000.00')
        self.create_student('No consent', consent=False)
        self.create_student(
            'Not due tomorrow',
            joining_date=date(2026, 1, 16),
        )
        self.create_student('No fee', fee=None)

        first_output = StringIO()
        call_command('print_due_reminders', stdout=first_output)
        second_output = StringIO()
        call_command('print_due_reminders', stdout=second_output)

        self.assertIn('Partial payment (1234567890)', first_output.getvalue())
        self.assertIn('750.00 unpaid for 2026-04-15', first_output.getvalue())
        self.assertIn('Printed 1 reminder(s)', first_output.getvalue())
        self.assertNotIn('Fully paid', first_output.getvalue())
        self.assertNotIn('No consent', first_output.getvalue())
        self.assertNotIn('Not due tomorrow', first_output.getvalue())
        self.assertNotIn('Partial payment (1234567890)', second_output.getvalue())
        self.assertIn('Printed 0 reminder(s)', second_output.getvalue())
        self.assertEqual(
            DueReminderLog.objects.filter(student=partial, due_date=self.due_date).count(),
            1,
        )
