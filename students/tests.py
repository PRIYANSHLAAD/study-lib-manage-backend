from datetime import date
from decimal import Decimal
from unittest.mock import patch
from urllib.parse import parse_qs, urlparse

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APIClient

from payments.models import Payment
from students.models import Student


class StudentAPITests(TestCase):
    def setUp(self):
        user_model = get_user_model()
        self.owner = user_model.objects.create_user(username='owner')
        self.other_owner = user_model.objects.create_user(username='other-owner')
        self.client = APIClient()
        self.client.force_authenticate(user=self.owner)
        self.students_url = reverse('student-list')

    def create_student(self, owner, name, phone):
        return Student.objects.create(
            owner=owner,
            name=name,
            phone=phone,
            joining_date=date(2026, 1, 15),
        )

    def test_create_assigns_owner_and_defaults_whatsapp_consent_to_false(self):
        response = self.client.post(
            self.students_url,
            {
                'name': 'Asha Patel',
                'phone': '+919876543210',
                'joining_date': '2026-01-15',
                'owner': self.other_owner.pk,
            },
            format='json',
        )

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        student = Student.objects.get(pk=response.data['id'])
        self.assertEqual(student.owner, self.owner)
        self.assertFalse(student.whatsapp_consent)

    def test_owner_can_list_and_search_only_their_students(self):
        own_student = self.create_student(self.owner, 'Asha Patel', '+919876543210')
        self.create_student(self.other_owner, 'Asha Other', '+919876543211')

        response = self.client.get(self.students_url, {'search': 'Asha'})

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual([item['id'] for item in response.data], [own_student.pk])

    def test_search_matches_phone_number(self):
        own_student = self.create_student(self.owner, 'Asha Patel', '+919876543210')

        response = self.client.get(self.students_url, {'search': '9876543210'})

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual([item['id'] for item in response.data], [own_student.pk])

    def test_owner_can_retrieve_and_edit_their_student(self):
        student = self.create_student(self.owner, 'Asha Patel', '+919876543210')
        detail_url = reverse('student-detail', args=[student.pk])

        retrieve_response = self.client.get(detail_url)
        update_response = self.client.patch(
            detail_url,
            {'name': 'Asha Shah', 'whatsapp_consent': True},
            format='json',
        )

        self.assertEqual(retrieve_response.status_code, status.HTTP_200_OK)
        self.assertEqual(update_response.status_code, status.HTTP_200_OK)
        student.refresh_from_db()
        self.assertEqual(student.name, 'Asha Shah')
        self.assertTrue(student.whatsapp_consent)

    def test_owner_cannot_retrieve_or_edit_another_owners_student(self):
        student = self.create_student(
            self.other_owner,
            'Other Student',
            '+919876543210',
        )
        detail_url = reverse('student-detail', args=[student.pk])

        retrieve_response = self.client.get(detail_url)
        update_response = self.client.patch(
            detail_url,
            {'name': 'Changed'},
            format='json',
        )

        self.assertEqual(retrieve_response.status_code, status.HTTP_404_NOT_FOUND)
        self.assertEqual(update_response.status_code, status.HTTP_404_NOT_FOUND)

    def test_student_endpoints_require_authentication(self):
        unauthenticated_client = APIClient()

        response = unauthenticated_client.get(self.students_url)

        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)

    @patch('students.views.timezone.localdate', return_value=date(2026, 1, 14))
    def test_reminder_link_is_only_returned_for_consented_unpaid_students_due_tomorrow(
        self,
        _today,
    ):
        due_tomorrow = Student.objects.create(
            owner=self.owner,
            name='Asha Patel',
            phone='+91 98765-43210',
            joining_date=date(2025, 12, 15),
            whatsapp_consent=True,
            monthly_fee=Decimal('1000.00'),
        )
        Payment.objects.create(
            owner=self.owner,
            student=due_tomorrow,
            amount=Decimal('200.00'),
            paid_on=date(2026, 1, 10),
            due_date=date(2026, 1, 15),
        )
        no_consent = Student.objects.create(
            owner=self.owner,
            name='No consent',
            phone='+919876543211',
            joining_date=date(2025, 12, 15),
            monthly_fee=Decimal('1000.00'),
        )
        not_due = Student.objects.create(
            owner=self.owner,
            name='Not due',
            phone='+919876543212',
            joining_date=date(2025, 12, 16),
            whatsapp_consent=True,
            monthly_fee=Decimal('1000.00'),
        )
        paid = Student.objects.create(
            owner=self.owner,
            name='Paid',
            phone='+919876543213',
            joining_date=date(2025, 12, 15),
            whatsapp_consent=True,
            monthly_fee=Decimal('1000.00'),
        )
        Payment.objects.create(
            owner=self.owner,
            student=paid,
            amount=Decimal('1000.00'),
            paid_on=date(2026, 1, 10),
            due_date=date(2026, 1, 15),
        )

        response = self.client.get(self.students_url)
        students_by_id = {student['id']: student for student in response.data}
        reminder_url = students_by_id[due_tomorrow.pk]['whatsapp_reminder_url']

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(urlparse(reminder_url).netloc, 'wa.me')
        self.assertEqual(urlparse(reminder_url).path, '/919876543210')
        message = parse_qs(urlparse(reminder_url).query)['text'][0]
        self.assertIn('800.00', message)
        self.assertIn('2026-01-15', message)
        self.assertIsNone(students_by_id[no_consent.pk]['whatsapp_reminder_url'])
        self.assertIsNone(students_by_id[not_due.pk]['whatsapp_reminder_url'])
        self.assertIsNone(students_by_id[paid.pk]['whatsapp_reminder_url'])
