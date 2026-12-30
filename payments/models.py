from decimal import Decimal

from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.utils import timezone

from common.models import OwnerScopedModel
from students.models import Student


class Payment(OwnerScopedModel):
    student = models.ForeignKey(
        Student,
        on_delete=models.PROTECT,
        related_name='payments',
    )
    amount = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        validators=[
            MinValueValidator(Decimal('0.01')),
            MaxValueValidator(Decimal('99999999.99')),
        ],
    )
    paid_on = models.DateField(default=timezone.localdate)
    due_date = models.DateField()

    class Meta:
        ordering = ['-paid_on', '-id']

    def __str__(self):
        return f'{self.student} paid {self.amount} on {self.paid_on}'


class DueReminderLog(OwnerScopedModel):
    student = models.ForeignKey(
        Student,
        on_delete=models.CASCADE,
        related_name='due_reminders',
    )
    due_date = models.DateField()
    printed_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=['student', 'due_date'],
                name='unique_due_reminder_per_student',
            ),
        ]
        ordering = ['due_date', 'student_id']

    def __str__(self):
        return f'Reminder for {self.student} due {self.due_date}'
