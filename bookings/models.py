from decimal import Decimal

from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.db.models import Q

from common.models import OwnerScopedModel
from students.models import Student


class LibraryTable(OwnerScopedModel):
    table_number = models.PositiveIntegerField(
        validators=[MinValueValidator(1)],
    )

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=['owner', 'table_number'],
                name='unique_table_number_per_owner',
            ),
        ]
        ordering = ['table_number']

    def __str__(self):
        return f'Table {self.table_number}'


class Booking(OwnerScopedModel):
    student = models.ForeignKey(
        Student,
        on_delete=models.PROTECT,
        related_name='bookings',
    )
    table = models.ForeignKey(
        LibraryTable,
        on_delete=models.PROTECT,
        related_name='bookings',
    )
    booking_date = models.DateField()
    full_day = models.BooleanField(default=False)
    table_reserved = models.BooleanField(default=False)
    start_time = models.TimeField(null=True, blank=True)
    duration_hours = models.DecimalField(
        max_digits=4,
        decimal_places=2,
        null=True,
        blank=True,
        validators=[
            MinValueValidator(Decimal('0.01')),
            MaxValueValidator(Decimal('24')),
        ],
    )

    class Meta:
        ordering = ['booking_date', 'start_time', 'table__table_number']
        constraints = [
            models.CheckConstraint(
                condition=(
                    Q(
                        full_day=True,
                        start_time__isnull=True,
                        duration_hours__isnull=True,
                    )
                    | Q(
                        full_day=False,
                        start_time__isnull=False,
                        duration_hours__gt=0,
                    )
                ),
                name='booking_time_fields_match_full_day',
            ),
            models.CheckConstraint(
                condition=Q(table_reserved=False) | Q(full_day=True),
                name='only_full_day_booking_can_reserve_table',
            ),
        ]

    def __str__(self):
        return f'{self.student} at {self.table} on {self.booking_date}'
