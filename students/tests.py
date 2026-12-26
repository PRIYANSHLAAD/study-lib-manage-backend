from datetime import date

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APIClient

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
