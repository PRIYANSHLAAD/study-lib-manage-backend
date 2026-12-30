import os
from datetime import date, timedelta
from decimal import Decimal
from io import StringIO
from unittest.mock import patch

from django.contrib import admin
from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.test import RequestFactory, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from dateutil.relativedelta import relativedelta
from rest_framework import status
from rest_framework.test import APIClient

from owners.models import OwnerDocument, OwnerPayment, OwnerProfile


class BootstrapSuperuserCommandTests(TestCase):
    @patch.dict(os.environ, {
        'DJANGO_SUPERUSER_USERNAME': 'initial-admin',
        'DJANGO_SUPERUSER_EMAIL': 'initial-admin@example.com',
        'DJANGO_SUPERUSER_PASSWORD': 'Strong-bootstrap-pass-908!',
    })
    def test_creates_and_repairs_existing_superuser_without_printing_password(self):
        output = StringIO()
        call_command('bootstrap_superuser', stdout=output)
        user = get_user_model().objects.get(username='initial-admin')
        self.assertTrue(user.is_active)
        self.assertTrue(user.is_staff)
        self.assertTrue(user.is_superuser)

        user.is_active = False
        user.is_staff = False
        user.is_superuser = False
        user.save(update_fields=['is_active', 'is_staff', 'is_superuser'])
        updated_output = StringIO()
        with patch.dict(
            os.environ,
            {'DJANGO_SUPERUSER_PASSWORD': 'Different-pass-908!'},
        ):
            call_command('bootstrap_superuser', stdout=updated_output)

        user.refresh_from_db()
        self.assertTrue(user.is_superuser)
        self.assertTrue(user.is_active)
        self.assertTrue(user.is_staff)
        self.assertTrue(user.check_password('Different-pass-908!'))
        self.assertNotIn('Strong-bootstrap-pass-908!', output.getvalue())
        self.assertNotIn('Different-pass-908!', updated_output.getvalue())

    @patch.dict(os.environ, {
        'DJANGO_SUPERUSER_USERNAME': 'existing-user',
        'DJANGO_SUPERUSER_EMAIL': 'existing@example.com',
        'DJANGO_SUPERUSER_PASSWORD': 'Strong-bootstrap-pass-908!',
    })
    def test_repairs_a_matching_regular_user(self):
        user = get_user_model().objects.create_user(username='existing-user')

        call_command('bootstrap_superuser', stdout=StringIO())

        user.refresh_from_db()
        self.assertTrue(user.is_active)
        self.assertTrue(user.is_staff)
        self.assertTrue(user.is_superuser)
        self.assertTrue(user.check_password('Strong-bootstrap-pass-908!'))

    @patch.dict(os.environ, {
        'DJANGO_SUPERUSER_USERNAME': '',
        'DJANGO_SUPERUSER_EMAIL': '',
        'DJANGO_SUPERUSER_PASSWORD': '',
    })
    def test_does_nothing_when_environment_values_are_missing(self):
        output = StringIO()

        call_command('bootstrap_superuser', stdout=output)

        self.assertEqual(get_user_model().objects.count(), 0)
        self.assertIn('skipped', output.getvalue())


class OwnerSignupAndAuthenticationTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.signup_url = reverse('owner-signup')
        self.login_url = reverse('api-token-login')

    @staticmethod
    def valid_pdf(name='owner-id.pdf'):
        return SimpleUploadedFile(
            name,
            b'%PDF-1.7\nprivate owner document\n%%EOF',
            content_type='application/pdf',
        )

    def signup_payload(self, **overrides):
        payload = {
            'full_name': 'Priya Owner',
            'phone': '+919876543210',
            'email': 'priya@example.com',
            'password': 'Strong-owner-pass-908!',
            'library_name': 'North Study Room',
            'library_address': '12 Main Road, Pune',
            'requested_lease_months': '6',
            'documents': [self.valid_pdf()],
        }
        payload.update(overrides)
        return payload

    def signup(self, **overrides):
        return self.client.post(
            self.signup_url,
            self.signup_payload(**overrides),
            format='multipart',
        )

    def test_signup_creates_pending_owner_and_private_documents(self):
        response = self.signup()

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(response.data['status'], OwnerProfile.Status.PENDING)
        self.assertEqual(response.data['requested_lease_months'], 6)
        self.assertEqual(len(response.data['documents']), 1)
        self.assertNotIn('file', response.data['documents'][0])

        user = get_user_model().objects.get(email='priya@example.com')
        profile = user.owner_profile
        document = OwnerDocument.objects.get(owner=user)
        self.assertTrue(user.check_password('Strong-owner-pass-908!'))
        self.assertEqual(profile.library_name, 'North Study Room')
        self.assertEqual(profile.status, OwnerProfile.Status.PENDING)
        self.assertEqual(
            bytes(document.file_data),
            b'%PDF-1.7\nprivate owner document\n%%EOF',
        )
        self.assertFalse(document.file.name)

    @override_settings(
        CORS_ALLOWED_ORIGINS=['https://study-lib-manage-front-m8be.netlify.app'],
    )
    def test_netlify_signup_preflight_is_allowed(self):
        origin = 'https://study-lib-manage-front-m8be.netlify.app'
        response = self.client.options(
            self.signup_url,
            HTTP_ORIGIN=origin,
            HTTP_ACCESS_CONTROL_REQUEST_METHOD='POST',
            HTTP_ACCESS_CONTROL_REQUEST_HEADERS='content-type',
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response['Access-Control-Allow-Origin'], origin)
        self.assertIn('POST', response['Access-Control-Allow-Methods'])

    def test_pending_owner_cannot_login_or_receive_token(self):
        self.signup()

        response = self.client.post(
            self.login_url,
            {
                'username': 'priya',
                'password': 'Strong-owner-pass-908!',
            },
            format='json',
        )

        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(response.data['status'], OwnerProfile.Status.PENDING)
        self.assertFalse(response.data.get('token'))

    def test_owner_can_login_after_superuser_approval(self):
        self.signup()
        user = get_user_model().objects.get(email='priya@example.com')
        user.owner_profile.status = OwnerProfile.Status.APPROVED
        user.owner_profile.subscription_start_date = timezone.localdate()
        user.owner_profile.subscription_end_date = (
            timezone.localdate() + timedelta(days=30)
        )
        user.owner_profile.subscription_months = 1
        user.owner_profile.save()

        response = self.client.post(
            self.login_url,
            {
                'username': 'priya',
                'password': 'Strong-owner-pass-908!',
            },
            format='json',
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertTrue(response.data['token'])

    def test_rejected_owner_cannot_login(self):
        self.signup()
        user = get_user_model().objects.get(email='priya@example.com')
        user.owner_profile.status = OwnerProfile.Status.REJECTED
        user.owner_profile.save(update_fields=['status'])

        response = self.client.post(
            self.login_url,
            {
                'username': 'priya',
                'password': 'Strong-owner-pass-908!',
            },
            format='json',
        )

        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(response.data['status'], OwnerProfile.Status.REJECTED)

    def test_email_is_the_login_username_when_available(self):
        response = self.signup()

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(response.data['username'], 'priya')

    def test_signup_rejects_duplicate_email_and_invalid_documents(self):
        first = self.signup()
        duplicate = self.signup(documents=[self.valid_pdf('second.pdf')])
        invalid_document = self.signup(
            email='other@example.com',
            documents=[
                SimpleUploadedFile(
                    'malware.exe',
                    b'MZ invalid document',
                    content_type='application/octet-stream',
                ),
            ],
        )

        self.assertEqual(first.status_code, status.HTTP_201_CREATED)
        self.assertEqual(duplicate.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('email', duplicate.data)
        self.assertEqual(invalid_document.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('documents', invalid_document.data)

    def test_signup_rejects_oversized_and_missing_documents(self):
        oversized = SimpleUploadedFile(
            'large.pdf',
            b'%PDF-' + b'x' * (1024 * 1024),
            content_type='application/pdf',
        )
        oversized.size += 1
        too_large = self.signup(documents=[oversized])
        missing = self.client.post(
            self.signup_url,
            {
                'full_name': 'Another Owner',
                'phone': '1234567890',
                'email': 'another@example.com',
                'password': 'Strong-owner-pass-908!',
                'library_name': 'South Study Room',
                'library_address': 'Test address',
                'requested_lease_months': '3',
            },
            format='multipart',
        )

        self.assertEqual(too_large.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(missing.status_code, status.HTTP_400_BAD_REQUEST)


class ApprovedOwnerTokenTests(TestCase):
    def setUp(self):
        User = get_user_model()
        self.owner = User.objects.create_user(
            username='existing-owner',
            email='existing@example.com',
            password='test-password-123',
        )
        self.profile = OwnerProfile.objects.create(
            user=self.owner,
            full_name='Existing Owner',
            phone='1234567890',
            library_name='Existing Library',
            library_address='Test address',
            requested_lease_months=12,
            status=OwnerProfile.Status.APPROVED,
            subscription_start_date=timezone.localdate(),
            subscription_end_date=timezone.localdate() + timedelta(days=30),
            subscription_months=1,
        )
        self.client = APIClient()
        login = self.client.post(
            reverse('api-token-login'),
            {'username': 'existing-owner', 'password': 'test-password-123'},
            format='json',
        )
        self.assertEqual(login.status_code, status.HTTP_200_OK)
        self.client.credentials(HTTP_AUTHORIZATION=f"Token {login.data['token']}")

    def test_approved_owner_token_can_access_own_profile(self):
        response = self.client.get(reverse('owner-profile'))

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data['id'], self.profile.pk)
        self.assertEqual(response.data['library_name'], 'Existing Library')

    def test_suspended_or_rejected_existing_token_is_blocked(self):
        for owner_status in (
            OwnerProfile.Status.SUSPENDED,
            OwnerProfile.Status.REJECTED,
            OwnerProfile.Status.PENDING,
        ):
            with self.subTest(owner_status=owner_status):
                self.profile.status = owner_status
                self.profile.save(update_fields=['status'])

                response = self.client.get(reverse('owner-profile'))

                self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)

        self.profile.status = OwnerProfile.Status.APPROVED
        self.profile.save(update_fields=['status'])
        restored = self.client.get(reverse('owner-profile'))
        self.assertEqual(restored.status_code, status.HTTP_200_OK)

    def test_expired_approved_owner_cannot_login_or_use_existing_token(self):
        self.profile.subscription_end_date = timezone.localdate() - timedelta(days=1)
        self.profile.save(update_fields=['subscription_end_date'])

        login = APIClient().post(
            reverse('api-token-login'),
            {'username': 'existing-owner', 'password': 'test-password-123'},
            format='json',
        )
        protected = self.client.get(reverse('owner-profile'))

        self.assertEqual(login.status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(login.data['detail'], 'Owner subscription has expired.')
        self.assertEqual(protected.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_owner_documents_are_private_and_owner_scoped(self):
        own_document = OwnerDocument.objects.create(
            owner=self.owner,
            file_data=self.valid_pdf().read(),
            original_filename='owner-id.pdf',
        )
        other_user = get_user_model().objects.create_user(username='other')
        other_document = OwnerDocument.objects.create(
            owner=other_user,
            file_data=self.valid_pdf('other.pdf').read(),
            original_filename='other.pdf',
        )

        listing = self.client.get(reverse('owner-document-list'))
        download = self.client.get(
            reverse('owner-document-download', args=[own_document.pk]),
        )
        foreign_download = self.client.get(
            reverse('owner-document-download', args=[other_document.pk]),
        )

        self.assertEqual(listing.status_code, status.HTTP_200_OK)
        self.assertEqual([item['id'] for item in listing.data], [own_document.pk])
        self.assertNotIn('file', listing.data[0])
        self.assertEqual(download.status_code, status.HTTP_200_OK)
        self.assertEqual(download['X-Content-Type-Options'], 'nosniff')
        download.close()
        self.assertEqual(foreign_download.status_code, status.HTTP_404_NOT_FOUND)

    @staticmethod
    def valid_pdf(name='owner-id.pdf'):
        return SimpleUploadedFile(
            name,
            b'%PDF-1.7\nprivate owner document\n%%EOF',
            content_type='application/pdf',
        )


class OwnerAdminPermissionTests(TestCase):
    def setUp(self):
        user_model = get_user_model()
        self.staff = user_model.objects.create_user(
            username='staff',
            password='staff-password',
            is_staff=True,
        )
        self.superuser = user_model.objects.create_superuser(
            username='root',
            email='root@example.com',
            password='root-password',
        )
        self.owner = user_model.objects.create_user(username='owner')
        self.profile = OwnerProfile.objects.create(
            user=self.owner,
            full_name='Library Owner',
            phone='1234567890',
            library_name='Library',
            library_address='Address',
            requested_lease_months=3,
        )
        self.document = OwnerDocument.objects.create(
            owner=self.owner,
            file_data=SimpleUploadedFile(
                'identity.pdf',
                b'%PDF-1.7\nprivate admin document\n%%EOF',
                content_type='application/pdf',
            ).read(),
            original_filename='identity.pdf',
        )

    def test_only_superusers_can_open_owner_profile_and_document_admin(self):
        staff_site = APIClient()
        staff_site.force_login(self.staff)
        superuser_site = APIClient()
        superuser_site.force_login(self.superuser)

        profile_url = reverse('admin:owners_ownerprofile_changelist')
        document_url = reverse('admin:owners_ownerdocument_changelist')
        secure_download_url = reverse(
            'admin:owners_ownerdocument_download',
            args=[self.document.pk],
        )

        self.assertEqual(staff_site.get(profile_url).status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(staff_site.get(document_url).status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(
            superuser_site.get(profile_url).status_code,
            status.HTTP_200_OK,
        )
        self.assertEqual(
            superuser_site.get(document_url).status_code,
            status.HTTP_200_OK,
        )
        download = superuser_site.get(secure_download_url)
        self.assertEqual(download.status_code, status.HTTP_200_OK)
        self.assertEqual(
            b''.join(download.streaming_content),
            b'%PDF-1.7\nprivate admin document\n%%EOF',
        )

    def test_only_superuser_can_record_owner_subscription_payment(self):
        staff_site = APIClient()
        staff_site.force_login(self.staff)
        superuser_site = APIClient()
        superuser_site.force_login(self.superuser)
        add_url = reverse('admin:owners_ownerpayment_add')
        data = {
            'owner': self.owner.pk,
            'months': 3,
            'paid_date': '2026-12-27',
            'receipt_number': 'REC-2026-001',
            '_save': 'Save',
        }

        denied = staff_site.get(add_url)
        response = superuser_site.post(add_url, data)
        payment = OwnerPayment.objects.get(receipt_number='REC-2026-001')

        self.assertEqual(denied.status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(response.status_code, status.HTTP_302_FOUND)
        self.assertEqual(payment.amount, Decimal('6000.00'))
        self.assertIsNone(payment.period_start)
        self.assertIsNone(payment.period_end)

    def test_approval_is_separate_and_requires_payment(self):
        site = APIClient()
        site.force_login(self.superuser)
        changelist = reverse('admin:owners_ownerprofile_changelist')
        response = site.post(
            changelist,
            {
                'action': 'approve_selected_owners',
                '_selected_action': [str(self.profile.pk)],
                'index': 0,
            },
        )

        self.profile.refresh_from_db()
        self.assertEqual(response.status_code, status.HTTP_302_FOUND)
        self.assertEqual(self.profile.status, OwnerProfile.Status.PENDING)
        self.assertIsNone(self.profile.subscription_start_date)

    def test_approval_sets_initial_term_from_approval_date(self):
        payment = OwnerPayment.objects.create(
            owner=self.owner,
            months=1,
            amount='1.00',
            paid_date=timezone.localdate(),
            receipt_number='REC-INITIAL',
        )
        site = APIClient()
        site.force_login(self.superuser)

        response = site.post(
            reverse('admin:owners_ownerprofile_changelist'),
            {
                'action': 'approve_selected_owners',
                '_selected_action': [str(self.profile.pk)],
                'index': 0,
            },
        )

        self.profile.refresh_from_db()
        payment.refresh_from_db()
        self.assertEqual(response.status_code, status.HTTP_302_FOUND)
        self.assertEqual(self.profile.status, OwnerProfile.Status.APPROVED)
        self.assertEqual(self.profile.subscription_start_date, timezone.localdate())
        self.assertEqual(payment.period_start, self.profile.subscription_start_date)
        self.assertEqual(payment.period_end, self.profile.subscription_end_date)
        self.assertEqual(payment.amount, Decimal('2000.00'))

    @patch('owners.admin.timezone.localdate', return_value=date(2026, 2, 1))
    def test_renewal_uses_anchor_month_end_without_drifting(self, _today):
        anchor = date(2026, 1, 31)
        self.profile.status = OwnerProfile.Status.APPROVED
        self.profile.subscription_start_date = anchor
        self.profile.subscription_end_date = date(2026, 2, 27)
        self.profile.subscription_months = 1
        self.profile.save()

        payment = OwnerPayment(
            owner=self.owner,
            months=1,
            amount='0.00',
            paid_date=timezone.localdate(),
            receipt_number='REC-RENEWAL',
        )
        admin_request = RequestFactory().post('/')
        admin_request.user = self.superuser
        admin.site._registry[OwnerPayment].save_model(
            admin_request,
            payment,
            form=None,
            change=False,
        )

        payment.refresh_from_db()
        self.profile.refresh_from_db()
        self.assertEqual(payment.amount, Decimal('2000.00'))
        self.assertEqual(payment.period_start, date(2026, 2, 28))
        self.assertEqual(payment.period_end, date(2026, 3, 30))
        self.assertEqual(self.profile.subscription_months, 2)

    def test_expired_renewal_starts_today(self):
        self.profile.status = OwnerProfile.Status.APPROVED
        self.profile.subscription_start_date = date(2026, 1, 31)
        self.profile.subscription_end_date = timezone.localdate() - timedelta(days=1)
        self.profile.subscription_months = 1
        self.profile.save()
        payment = OwnerPayment(
            owner=self.owner,
            months=1,
            amount='1.00',
            paid_date=timezone.localdate(),
            receipt_number='REC-EXPIRED',
        )
        admin_request = RequestFactory().post('/')
        admin_request.user = self.superuser

        admin.site._registry[OwnerPayment].save_model(
            admin_request,
            payment,
            form=None,
            change=False,
        )

        self.assertEqual(payment.period_start, timezone.localdate())
        self.assertEqual(
            payment.period_end,
            timezone.localdate() + relativedelta(months=1) - timedelta(days=1),
        )
