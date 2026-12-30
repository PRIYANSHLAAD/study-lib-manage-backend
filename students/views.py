from datetime import timedelta

from django.db import transaction
from django.db.models import Q, Sum
from django.utils import timezone
from rest_framework import filters, mixins, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from common.viewsets import OwnerScopedViewSetMixin
from students.billing import build_billing_summary
from students.models import Student
from students.serializers import StudentSerializer


class StudentViewSet(
    OwnerScopedViewSetMixin,
    mixins.CreateModelMixin,
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    mixins.UpdateModelMixin,
    viewsets.GenericViewSet,
):
    queryset = Student.objects.all()
    serializer_class = StudentSerializer
    permission_classes = [IsAuthenticated]
    filter_backends = [filters.SearchFilter]
    search_fields = ['name', 'phone']

    def update(self, request, *args, **kwargs):
        with transaction.atomic():
            return super().update(request, *args, **kwargs)

    def get_queryset(self):
        tomorrow = timezone.localdate() + timedelta(days=1)
        return super().get_queryset().annotate(
            tomorrow_paid_amount=Sum(
                'payments__amount',
                filter=Q(payments__due_date=tomorrow),
            ),
        )

    @action(detail=True, methods=['get'])
    def billing(self, request, pk=None):
        student = self.get_object()
        try:
            months = int(request.query_params.get('months', 12))
        except ValueError as exc:
            raise ValidationError(
                {'months': 'Provide a whole number from 1 to 36.'},
            ) from exc
        if not 1 <= months <= 36:
            raise ValidationError({'months': 'Provide a whole number from 1 to 36.'})
        return Response(build_billing_summary(student, months=months))
