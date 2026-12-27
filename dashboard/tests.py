from datetime import date, datetime, time
from decimal import Decimal
from unittest.mock import patch
from zoneinfo import ZoneInfo

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APIClient

from bookings.models import Booking, LibraryTable
from payments.models import Payment
from students.models import Student


class DashboardAPITests(TestCase):
    def setUp(self):
        user_model = get_user_model()
        self.owner = user_model.objects.create_user(username='owner')
        self.other_owner = user_model.objects.create_user(username='other-owner')
        self.client = APIClient()
        self.client.force_authenticate(user=self.owner)
        self.dashboard_url = reverse('dashboard')

    @staticmethod
    def create_student(owner, name, joining_date, monthly_fee='1000.00'):
        return Student.objects.create(
            owner=owner,
            name=name,
            phone='1234567890',
            joining_date=joining_date,
            monthly_fee=Decimal(monthly_fee),
        )

    def test_dashboard_counts_owner_tables_students_dues_and_monthly_collection(self):
        student = self.create_student(
            self.owner,
            'Owner student',
            date(2026, 1, 15),
        )
        other_student = self.create_student(
            self.other_owner,
            'Other student',
            date(2026, 1, 15),
        )
        full_day_table = LibraryTable.objects.create(owner=self.owner, table_number=1)
        current_table = LibraryTable.objects.create(owner=self.owner, table_number=2)
        later_table = LibraryTable.objects.create(owner=self.owner, table_number=3)
        LibraryTable.objects.create(owner=self.other_owner, table_number=4)

        Booking.objects.create(
            owner=self.owner,
            student=student,
            table=full_day_table,
            booking_date=date(2026, 4, 15),
            full_day=True,
            table_reserved=True,
        )
        Booking.objects.create(
            owner=self.owner,
            student=student,
            table=current_table,
            booking_date=date(2026, 4, 15),
            start_time=time(9, 0),
            duration_hours=Decimal('2.00'),
        )
        Booking.objects.create(
            owner=self.owner,
            student=student,
            table=later_table,
            booking_date=date(2026, 4, 15),
            start_time=time(11, 0),
            duration_hours=Decimal('2.00'),
        )
        Payment.objects.create(
            owner=self.owner,
            student=student,
            amount=Decimal('700.00'),
            paid_on=date(2026, 4, 2),
            due_date=date(2026, 2, 15),
        )
        Payment.objects.create(
            owner=self.owner,
            student=student,
            amount=Decimal('500.00'),
            paid_on=date(2026, 3, 31),
            due_date=date(2026, 3, 15),
        )
        Payment.objects.create(
            owner=self.other_owner,
            student=other_student,
            amount=Decimal('900.00'),
            paid_on=date(2026, 4, 3),
            due_date=date(2026, 2, 15),
        )
        current_time = datetime(
            2026,
            4,
            15,
            10,
            0,
            tzinfo=ZoneInfo('Asia/Kolkata'),
        )

        with (
            patch('dashboard.views.timezone.localdate', return_value=date(2026, 4, 15)),
            patch('dashboard.views.timezone.localtime', return_value=current_time),
        ):
            response = self.client.get(self.dashboard_url)

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data['total_students'], 1)
        self.assertEqual(response.data['total_tables'], 3)
        self.assertEqual(response.data['free_seats'], 1)
        self.assertEqual(response.data['outstanding_dues'], '1800.00')
        self.assertEqual(response.data['students_with_dues'], 1)
        self.assertEqual(response.data['monthly_collection'], '700.00')
        self.assertEqual(response.data['collection_month'], '2026-04')

    def test_dashboard_requires_authentication(self):
        response = APIClient().get(self.dashboard_url)

        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)
