from datetime import date
from pathlib import Path

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.urls import reverse
from rest_framework import status
from rest_framework.exceptions import ValidationError
from rest_framework.test import APIClient

from students.documents import MAX_DOCUMENT_SIZE, validate_student_document
from students.models import Student, StudentDocument


class StudentDocumentAPITests(TestCase):
    def setUp(self):
        user_model = get_user_model()
        self.owner = user_model.objects.create_user(username='owner')
        self.other_owner = user_model.objects.create_user(username='other-owner')
        self.student = self.create_student(self.owner, 'Owner student')
        self.other_student = self.create_student(self.other_owner, 'Other student')
        self.client = APIClient()
        self.client.force_authenticate(user=self.owner)
        self.documents_url = reverse('student-document-list')

    @staticmethod
    def create_student(owner, name):
        return Student.objects.create(
            owner=owner,
            name=name,
            phone='1234567890',
            joining_date=date(2026, 1, 1),
        )

    @staticmethod
    def valid_pdf(name='identity.pdf'):
        return SimpleUploadedFile(
            name,
            b'%PDF-1.7\nprivate student document\n%%EOF',
            content_type='application/pdf',
        )

    def upload_document(
        self,
        student=None,
        file=None,
        document_type='government_id',
    ):
        response = self.client.post(
            self.documents_url,
            {
                'student': (student or self.student).pk,
                'document_type': document_type,
                'file': file or self.valid_pdf(),
            },
            format='multipart',
        )
        if response.status_code == status.HTTP_201_CREATED:
            document = StudentDocument.objects.get(pk=response.data['id'])
            self.assertEqual(document.document_type, document_type)
            self.addCleanup(document.file.delete, save=False)
        return response

    def test_upload_uses_private_storage_and_download_requires_owner_auth(self):
        response = self.upload_document()

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertNotIn('file', response.data)
        document = StudentDocument.objects.get(pk=response.data['id'])
        private_root = Path(settings.PRIVATE_DOCUMENT_ROOT).resolve()
        self.assertTrue(
            Path(document.file.path).resolve().is_relative_to(private_root),
        )

        download = self.client.get(
            reverse('student-document-download', args=[document.pk]),
        )

        self.assertEqual(download.status_code, status.HTTP_200_OK)
        self.assertIn('attachment', download['Content-Disposition'])
        self.assertEqual(
            b''.join(download.streaming_content),
            b'%PDF-1.7\nprivate student document\n%%EOF',
        )
        self.assertEqual(download['X-Content-Type-Options'], 'nosniff')

    def test_owner_cannot_upload_for_or_download_another_owners_student(self):
        foreign_upload = self.upload_document(student=self.other_student)
        other_document = StudentDocument.objects.create(
            owner=self.other_owner,
            student=self.other_student,
            document_type=StudentDocument.DocumentType.GOVERNMENT_ID,
            file=self.valid_pdf(),
            original_filename='identity.pdf',
        )
        self.addCleanup(other_document.file.delete, save=False)

        response = self.client.get(
            reverse('student-document-download', args=[other_document.pk]),
        )

        self.assertEqual(foreign_upload.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)

    def test_list_only_returns_authenticated_owners_documents(self):
        own_upload = self.upload_document()
        other_document = StudentDocument.objects.create(
            owner=self.other_owner,
            student=self.other_student,
            document_type=StudentDocument.DocumentType.GOVERNMENT_ID,
            file=self.valid_pdf(),
            original_filename='identity.pdf',
        )
        self.addCleanup(other_document.file.delete, save=False)

        response = self.client.get(self.documents_url)

        self.assertEqual(own_upload.status_code, status.HTTP_201_CREATED)
        self.assertEqual(
            [item['id'] for item in response.data],
            [own_upload.data['id']],
        )

    def test_rejects_unsupported_or_mismatched_file_content(self):
        response = self.upload_document(
            document_type='government_id',
            file=SimpleUploadedFile(
                'script.pdf',
                b'<script>alert(1)</script>',
                content_type='application/pdf',
            ),
        )

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_rejects_documents_larger_than_ten_megabytes(self):
        oversized_file = SimpleUploadedFile(
            'large.pdf',
            b'%PDF-1.7',
        )
        oversized_file.size = MAX_DOCUMENT_SIZE + 1

        with self.assertRaisesMessage(ValidationError, '10 MB or smaller'):
            validate_student_document(oversized_file, 'government_id')

    def test_passport_photo_only_accepts_jpeg_and_png(self):
        rejected = self.upload_document(
            document_type='passport_photo',
            file=self.valid_pdf('photo.pdf'),
        )
        accepted = self.upload_document(
            document_type='passport_photo',
            file=SimpleUploadedFile(
                'photo.png',
                b'\x89PNG\r\n\x1a\nvalid image bytes',
                content_type='image/png',
            ),
        )

        self.assertEqual(rejected.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(accepted.status_code, status.HTTP_201_CREATED)
        document = StudentDocument.objects.get(pk=accepted.data['id'])
        self.assertEqual(document.document_type, 'passport_photo')
        self.addCleanup(document.file.delete, save=False)

    def test_reupload_replaces_existing_document_in_same_slot(self):
        first = self.upload_document(file=self.valid_pdf('old-id.pdf'))
        first_document = StudentDocument.objects.get(pk=first.data['id'])
        old_name = first_document.file.name
        storage = first_document.file.storage
        self.assertTrue(storage.exists(old_name))

        with self.captureOnCommitCallbacks(execute=True):
            replacement = self.upload_document(file=self.valid_pdf('new-id.pdf'))

        self.assertEqual(replacement.status_code, status.HTTP_201_CREATED)
        self.assertEqual(replacement.data['id'], first.data['id'])
        self.assertEqual(replacement.data['original_filename'], 'new-id.pdf')
        self.assertFalse(storage.exists(old_name))
        first_document.refresh_from_db()
        self.assertEqual(first_document.original_filename, 'new-id.pdf')
        self.addCleanup(first_document.file.delete, save=False)

    def test_student_can_have_one_document_in_each_slot(self):
        photo = self.upload_document(
            document_type='passport_photo',
            file=SimpleUploadedFile(
                'photo.png',
                b'\x89PNG\r\n\x1a\nvalid image bytes',
                content_type='image/png',
            ),
        )
        government_id = self.upload_document()

        self.assertEqual(photo.status_code, status.HTTP_201_CREATED)
        self.assertEqual(government_id.status_code, status.HTTP_201_CREATED)
        self.assertEqual(
            set(
                StudentDocument.objects.filter(student=self.student).values_list(
                    'document_type',
                    flat=True,
                )
            ),
            {'passport_photo', 'government_id'},
        )
        for document in StudentDocument.objects.filter(student=self.student):
            self.addCleanup(document.file.delete, save=False)

    def test_document_list_rejects_invalid_student_filter(self):
        response = self.client.get(self.documents_url, {'student': 'not-an-id'})

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_document_endpoints_require_authentication(self):
        response = APIClient().get(self.documents_url)

        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)
