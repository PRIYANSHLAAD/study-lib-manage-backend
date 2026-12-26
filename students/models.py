from decimal import Decimal

from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models

from common.models import OwnerScopedModel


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
