from datetime import date
from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import Mock

from django.contrib.auth import get_user_model
from django.db import models
from django.test import TestCase
from django.utils import timezone
from django.urls import reverse
from rest_framework import status, viewsets
from rest_framework.test import APIClient, APIRequestFactory
from rest_framework.response import Response
from rest_framework.views import APIView

from common.models import OwnerScopedModel
from common.viewsets import OwnerScopedModelViewSet, OwnerScopedViewSetMixin
from owners.models import OwnerProfile


class OwnerScopedTestRecord(OwnerScopedModel):
    name = models.CharField(max_length=100)

    class Meta:
        app_label = 'common'


class TokenLoginTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(
            username='owner',
            password='test-password-123',
        )
        OwnerProfile.objects.create(
            user=self.user,
            full_name='Library Owner',
            phone='1234567890',
            library_name='Owner Library',
            library_address='Test address',
            requested_lease_months=12,
            status=OwnerProfile.Status.APPROVED,
            subscription_start_date=timezone.localdate(),
            subscription_end_date=timezone.localdate() + timedelta(days=30),
            subscription_months=1,
        )

    def test_login_returns_token_for_valid_credentials(self):
        response = APIClient().post(
            reverse('api-token-login'),
            {'username': 'owner', 'password': 'test-password-123'},
            format='json',
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertTrue(response.data['token'])

    def test_login_rejects_invalid_credentials(self):
        response = APIClient().post(
            reverse('api-token-login'),
            {'username': 'owner', 'password': 'wrong-password'},
            format='json',
        )

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_api_views_require_authentication_by_default(self):
        class ProtectedView(APIView):
            def get(self, request):
                return Response()

        response = ProtectedView.as_view()(APIRequestFactory().get('/'))

        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)


class OwnerScopedViewSetTests(TestCase):
    def setUp(self):
        self.owner = get_user_model().objects.create_user(username='owner')
        self.other_owner = get_user_model().objects.create_user(username='other')

    def make_view(self, user):
        view = OwnerScopedModelViewSet()
        view.queryset = OwnerScopedTestRecord.objects.all()
        view.request = SimpleNamespace(user=user)
        return view

    def test_queryset_is_filtered_to_request_owner(self):
        OwnerScopedTestRecord.objects.create(owner=self.owner, name='owner record')
        OwnerScopedTestRecord.objects.create(
            owner=self.other_owner,
            name='other owner record',
        )
        view = self.make_view(self.owner)

        records = list(view.get_queryset())

        self.assertEqual([record.name for record in records], ['owner record'])

    def test_create_always_assigns_request_owner(self):
        view = self.make_view(self.owner)
        serializer = Mock()

        view.perform_create(serializer)

        serializer.save.assert_called_once_with(owner=self.owner)

    def test_anonymous_queryset_is_empty(self):
        class TestViewSet(OwnerScopedViewSetMixin, viewsets.GenericViewSet):
            pass

        anonymous_user = SimpleNamespace(is_authenticated=False)
        view = TestViewSet()
        view.request = SimpleNamespace(user=anonymous_user)
        view.queryset = Mock()

        queryset = view.get_queryset()

        view.queryset.none.assert_called_once_with()
        self.assertIs(queryset, view.queryset.none.return_value)
