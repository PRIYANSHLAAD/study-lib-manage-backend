from datetime import timedelta
from decimal import Decimal

from django.core.management.base import BaseCommand
from django.db import transaction
from django.db.models import Sum
from django.utils import timezone

from payments.models import DueReminderLog, Payment
from students.billing import monthly_due_date
from students.models import Student


class Command(BaseCommand):
    help = 'Print one-time reminders for consenting students with fees due tomorrow.'

    def handle(self, *args, **options):
        due_date = timezone.localdate() + timedelta(days=1)
        student_ids = Student.objects.filter(
            whatsapp_consent=True,
            monthly_fee__isnull=False,
            joining_date__lt=due_date,
        ).order_by('pk').values_list('pk', flat=True)
        reminder_count = 0

        for student_id in student_ids:
            with transaction.atomic():
                student = Student.objects.select_for_update().get(pk=student_id)
                cycle_number = (
                    (due_date.year - student.joining_date.year) * 12
                    + due_date.month
                    - student.joining_date.month
                )
                if (
                    not student.whatsapp_consent
                    or student.monthly_fee is None
                    or cycle_number < 1
                    or monthly_due_date(student.joining_date, cycle_number) != due_date
                ):
                    continue

                paid = Payment.objects.filter(
                    owner=student.owner,
                    student=student,
                    due_date=due_date,
                ).aggregate(total=Sum('amount'))['total'] or Decimal('0.00')
                balance = student.monthly_fee - paid
                if balance <= 0:
                    continue

                _, created = DueReminderLog.objects.get_or_create(
                    owner=student.owner,
                    student=student,
                    due_date=due_date,
                )
                if not created:
                    continue

                self.stdout.write(
                    'Payment reminder: '
                    f'{student.name} ({student.phone}) has '
                    f'{balance.quantize(Decimal("0.01"))} unpaid for '
                    f'{due_date.isoformat()}.',
                )
                reminder_count += 1

        self.stdout.write(
            f'Printed {reminder_count} reminder(s) for {due_date.isoformat()}.',
        )
