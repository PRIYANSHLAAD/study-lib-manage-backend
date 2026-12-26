from datetime import date
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APIClient

from bookings.models import Booking, LibraryTable
from students.models import Student


class BookingAPITests(TestCase):
    def setUp(self):
        user_model = get_user_model()
        self.owner = user_model.objects.create_user(username='owner')
        self.other_owner = user_model.objects.create_user(username='other-owner')
        self.client = APIClient()
        self.client.force_authenticate(user=self.owner)
        self.student = self.create_student(self.owner, 'Mina', '6.00')
        self.other_student = self.create_student(
            self.other_owner,
            'Other',
            '6.00',
        )
        self.table = self.create_table(self.owner, 1)
        self.other_table = self.create_table(self.other_owner, 1)
        self.bookings_url = reverse('booking-list')
        self.tables_url = reverse('table-list')
        self.booking_date = '2026-12-27'

    @staticmethod
    def create_student(owner, name, paid_hours):
        return Student.objects.create(
            owner=owner,
            name=name,
            phone='1234567890',
            joining_date=date(2026, 1, 1),
            paid_hours_per_day=Decimal(paid_hours),
        )

    @staticmethod
    def create_table(owner, table_number):
        return LibraryTable.objects.create(
            owner=owner,
            table_number=table_number,
        )

    def timed_booking_payload(
        self,
        *,
        student=None,
        table=None,
        start_time='09:00',
        duration_hours='2.00',
        booking_date=None,
    ):
        return {
            'student': (student or self.student).pk,
            'table': (table or self.table).pk,
            'booking_date': booking_date or self.booking_date,
            'start_time': start_time,
            'duration_hours': duration_hours,
        }

    def test_owner_can_create_and_list_only_owned_tables(self):
        other_table = self.create_table(self.other_owner, 2)

        create_response = self.client.post(
            self.tables_url,
            {'table_number': 2},
            format='json',
        )
        list_response = self.client.get(self.tables_url)

        self.assertEqual(create_response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(
            [item['table_number'] for item in list_response.data],
            [1, 2],
        )
        self.assertNotIn(other_table.pk, [item['id'] for item in list_response.data])

    def test_table_numbers_must_be_unique_for_each_owner(self):
        response = self.client.post(
            self.tables_url,
            {'table_number': self.table.table_number},
            format='json',
        )

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_timed_booking_rejects_overlaps_but_allows_back_to_back(self):
        first = self.client.post(
            self.bookings_url,
            self.timed_booking_payload(),
            format='json',
        )
        overlap = self.client.post(
            self.bookings_url,
            self.timed_booking_payload(
                start_time='10:59',
                duration_hours='1.00',
            ),
            format='json',
        )
        back_to_back = self.client.post(
            self.bookings_url,
            self.timed_booking_payload(
                start_time='11:00',
                duration_hours='1.00',
            ),
            format='json',
        )

        self.assertEqual(first.status_code, status.HTTP_201_CREATED)
        self.assertEqual(overlap.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(back_to_back.status_code, status.HTTP_201_CREATED)

    def test_daily_paid_hours_are_enforced_across_tables(self):
        second_table = self.create_table(self.owner, 2)
        self.student.paid_hours_per_day = Decimal('3.00')
        self.student.save()
        first = self.client.post(
            self.bookings_url,
            self.timed_booking_payload(duration_hours='2.00'),
            format='json',
        )
        over_limit = self.client.post(
            self.bookings_url,
            self.timed_booking_payload(
                table=second_table,
                start_time='12:00',
                duration_hours='1.50',
            ),
            format='json',
        )

        self.assertEqual(first.status_code, status.HTTP_201_CREATED)
        self.assertEqual(over_limit.status_code, status.HTTP_400_BAD_REQUEST)

    def test_timed_booking_cannot_cross_midnight(self):
        response = self.client.post(
            self.bookings_url,
            self.timed_booking_payload(
                start_time='23:00',
                duration_hours='2.00',
            ),
            format='json',
        )

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_full_day_reserved_table_blocks_all_other_bookings(self):
        full_day = self.client.post(
            self.bookings_url,
            {
                'student': self.student.pk,
                'table': self.table.pk,
                'booking_date': self.booking_date,
                'full_day': True,
                'table_reserved': True,
            },
            format='json',
        )
        overlap = self.client.post(
            self.bookings_url,
            self.timed_booking_payload(),
            format='json',
        )

        self.assertEqual(full_day.status_code, status.HTTP_201_CREATED)
        self.assertEqual(overlap.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(full_day.data['table'], self.table.pk)

    def test_unreserved_full_day_student_gets_random_available_table(self):
        other_table = self.create_table(self.owner, 2)
        full_day = self.client.post(
            self.bookings_url,
            {
                'student': self.student.pk,
                'booking_date': self.booking_date,
                'full_day': True,
            },
            format='json',
        )

        self.assertEqual(full_day.status_code, status.HTTP_201_CREATED)
        self.assertIn(full_day.data['table'], [self.table.pk, other_table.pk])
        self.assertFalse(full_day.data['table_reserved'])

    def test_unreserved_full_day_student_gets_another_free_table(self):
        other_table = self.create_table(self.owner, 2)
        another_student = self.create_student(self.owner, 'Ravi', '6.00')
        reserved = self.client.post(
            self.bookings_url,
            {
                'student': self.student.pk,
                'table': self.table.pk,
                'booking_date': self.booking_date,
                'full_day': True,
                'table_reserved': True,
            },
            format='json',
        )
        walk_in = self.client.post(
            self.bookings_url,
            {
                'student': another_student.pk,
                'booking_date': self.booking_date,
                'full_day': True,
            },
            format='json',
        )

        self.assertEqual(reserved.status_code, status.HTTP_201_CREATED)
        self.assertEqual(walk_in.status_code, status.HTTP_201_CREATED)
        self.assertEqual(walk_in.data['table'], other_table.pk)

    def test_unreserved_full_day_booking_fails_when_no_table_is_available(self):
        self.client.post(
            self.bookings_url,
            {
                'student': self.student.pk,
                'table': self.table.pk,
                'booking_date': self.booking_date,
                'full_day': True,
                'table_reserved': True,
            },
            format='json',
        )
        another_student = self.create_student(self.owner, 'Ravi', '6.00')

        response = self.client.post(
            self.bookings_url,
            {
                'student': another_student.pk,
                'booking_date': self.booking_date,
                'full_day': True,
            },
            format='json',
        )

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_full_day_booking_requires_a_table_for_reserved_student(self):
        response = self.client.post(
            self.bookings_url,
            {
                'student': self.student.pk,
                'booking_date': self.booking_date,
                'full_day': True,
                'table_reserved': True,
            },
            format='json',
        )

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_owner_cannot_book_another_owners_student_or_table(self):
        foreign_student = self.client.post(
            self.bookings_url,
            self.timed_booking_payload(student=self.other_student),
            format='json',
        )
        foreign_table = self.client.post(
            self.bookings_url,
            self.timed_booking_payload(table=self.other_table),
            format='json',
        )

        self.assertEqual(foreign_student.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(foreign_table.status_code, status.HTTP_400_BAD_REQUEST)

    def test_booking_endpoints_require_authentication(self):
        response = APIClient().get(self.bookings_url)

        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_full_day_booking_uses_all_daily_paid_hours(self):
        full_day = self.client.post(
            self.bookings_url,
            {
                'student': self.student.pk,
                'table': self.table.pk,
                'booking_date': self.booking_date,
                'full_day': True,
                'table_reserved': True,
            },
            format='json',
        )
        another_booking = self.client.post(
            self.bookings_url,
            self.timed_booking_payload(
                table=self.create_table(self.owner, 2),
            ),
            format='json',
        )

        self.assertEqual(full_day.status_code, status.HTTP_201_CREATED)
        self.assertEqual(another_booking.status_code, status.HTTP_400_BAD_REQUEST)

    def test_paid_hours_cannot_be_reduced_below_existing_bookings(self):
        created = self.client.post(
            self.bookings_url,
            self.timed_booking_payload(duration_hours='3.00'),
            format='json',
        )

        response = self.client.patch(
            reverse('student-detail', args=[self.student.pk]),
            {'paid_hours_per_day': '2.00'},
            format='json',
        )

        self.assertEqual(created.status_code, status.HTTP_201_CREATED)
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)


class BookingIsolationTests(TestCase):
    def test_owner_cannot_retrieve_another_owners_booking(self):
        user_model = get_user_model()
        owner = user_model.objects.create_user(username='owner')
        other_owner = user_model.objects.create_user(username='other-owner')
        student = BookingAPITests.create_student(
            other_owner,
            'Other',
            '4.00',
        )
        table = BookingAPITests.create_table(other_owner, 7)
        booking = Booking.objects.create(
            owner=other_owner,
            student=student,
            table=table,
            booking_date=date(2026, 12, 27),
            start_time='09:00',
            duration_hours=Decimal('2.00'),
        )
        client = APIClient()
        client.force_authenticate(user=owner)

        response = client.get(reverse('booking-detail', args=[booking.pk]))

        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)
