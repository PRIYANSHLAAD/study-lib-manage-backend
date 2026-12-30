from datetime import timedelta
from decimal import Decimal
from pathlib import PurePosixPath
from uuid import uuid4

from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.utils import timezone
from dateutil.relativedelta import relativedelta

from common.models import OwnerScopedModel
from students.storage import PrivateDocumentStorage


class OwnerProfile(models.Model):
    class Status(models.TextChoices):
        PENDING = 'pending', 'Pending'
        APPROVED = 'approved', 'Approved'
        REJECTED = 'rejected', 'Rejected'
        SUSPENDED = 'suspended', 'Suspended'

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='owner_profile',
    )
    full_name = models.CharField(max_length=255)
    phone = models.CharField(max_length=20)
    library_name = models.CharField(max_length=255)
    library_address = models.TextField()
    status = models.CharField(
        max_length=16,
        choices=Status.choices,
        default=Status.PENDING,
    )
    requested_lease_months = models.PositiveSmallIntegerField(
        validators=[
            MinValueValidator(1),
            MaxValueValidator(120),
        ],
    )
    subscription_start_date = models.DateField(null=True, blank=True)
    subscription_end_date = models.DateField(null=True, blank=True)
    subscription_months = models.PositiveSmallIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)
    reviewed_at = models.DateTimeField(null=True, blank=True)
    reviewed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='reviewed_owner_profiles',
    )
    review_notes = models.TextField(blank=True)

    class Meta:
        ordering = ['status', 'created_at', 'pk']

    def __str__(self):
        return f'{self.full_name} - {self.library_name}'


def owner_document_upload_to(instance, filename):
    extension = PurePosixPath(filename.replace('\\', '/')).suffix.lower()
    return f'owner-documents/{instance.owner_id}/{uuid4().hex}{extension}'


class OwnerDocument(OwnerScopedModel):
    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='owner_documents',
        editable=False,
    )
    file = models.FileField(
        upload_to=owner_document_upload_to,
        storage=PrivateDocumentStorage(),
    )
    file_data = models.BinaryField(null=True, blank=True)
    original_filename = models.CharField(max_length=255)
    uploaded_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-uploaded_at', '-id']

    def __str__(self):
        return f'{self.owner} - {self.original_filename}'


class OwnerPayment(models.Model):
    MONTHLY_PRICE = Decimal('2000.00')

    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name='owner_subscription_payments',
    )
    months = models.PositiveSmallIntegerField(
        validators=[
            MinValueValidator(1),
            MaxValueValidator(120),
        ],
    )
    amount = models.DecimalField(
        max_digits=10,
        decimal_places=2,
    )
    paid_date = models.DateField(default=timezone.localdate)
    period_start = models.DateField(null=True, blank=True)
    period_end = models.DateField(null=True, blank=True)
    receipt_number = models.CharField(max_length=80, unique=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['paid_date', 'pk']

    def __str__(self):
        return f'{self.owner} - {self.receipt_number} - {self.amount}'

    def save(self, *args, **kwargs):
        if self.months < 1:
            raise ValueError('A subscription payment must cover at least one month.')
        self.amount = self.MONTHLY_PRICE * self.months
        super().save(*args, **kwargs)


def subscription_period_end(anchor_date, months):
    return anchor_date + relativedelta(months=months) - timedelta(days=1)


def next_subscription_period_start(current_end, today=None):
    today = today or timezone.localdate()
    if current_end is not None and current_end >= today:
        return current_end + timedelta(days=1)
    return today
