from decimal import Decimal
from pathlib import PurePosixPath
from uuid import uuid4

from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models

from common.models import OwnerScopedModel
from students.storage import PrivateDocumentStorage


class Student(OwnerScopedModel):
    name = models.CharField(max_length=255)
    phone = models.CharField(max_length=20)
    joining_date = models.DateField()
    whatsapp_consent = models.BooleanField(default=False)
    paid_hours_per_day = models.DecimalField(
        max_digits=4,
        decimal_places=2,
        null=True,
        blank=True,
        validators=[
            MinValueValidator(Decimal('0.01')),
            MaxValueValidator(Decimal('24')),
        ],
    )
    monthly_fee = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        null=True,
        blank=True,
        validators=[
            MinValueValidator(Decimal('0.01')),
            MaxValueValidator(Decimal('99999999.99')),
        ],
    )

    def __str__(self):
        return self.name


def student_document_upload_to(instance, filename):
    extension = PurePosixPath(filename.replace('\\', '/')).suffix.lower()
    return (
        f'students/{instance.owner_id}/{instance.student_id}/'
        f'{instance.document_type}/{uuid4().hex}{extension}'
    )


class StudentDocument(OwnerScopedModel):
    class DocumentType(models.TextChoices):
        PASSPORT_PHOTO = 'passport_photo', 'Passport-size photo'
        GOVERNMENT_ID = 'government_id', 'Government ID'

    student = models.ForeignKey(
        Student,
        on_delete=models.CASCADE,
        related_name='documents',
    )
    document_type = models.CharField(
        max_length=32,
        choices=DocumentType.choices,
        null=True,
        blank=True,
    )
    file = models.FileField(
        upload_to=student_document_upload_to,
        storage=PrivateDocumentStorage(),
    )
    file_data = models.BinaryField(null=True, blank=True)
    original_filename = models.CharField(max_length=255)
    uploaded_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-uploaded_at', '-id']
        constraints = [
            models.UniqueConstraint(
                fields=['student', 'document_type'],
                name='unique_student_document_type',
            ),
        ]

    def save(self, *args, **kwargs):
        if self.student_id and self.owner_id != self.student.owner_id:
            raise ValueError('Document owner must match student owner.')
        super().save(*args, **kwargs)

    def __str__(self):
        return self.original_filename
