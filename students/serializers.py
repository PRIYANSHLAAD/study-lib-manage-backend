import re
from datetime import timedelta
from decimal import Decimal
from urllib.parse import urlencode

from django.db import transaction
from django.utils import timezone
from rest_framework import serializers

from students.billing import monthly_due_date
from students.models import Student


class StudentSerializer(serializers.ModelSerializer):
    whatsapp_reminder_url = serializers.SerializerMethodField()

    class Meta:
        model = Student
        fields = [
            'id',
            'name',
            'phone',
            'joining_date',
            'whatsapp_consent',
            'paid_hours_per_day',
            'monthly_fee',
            'whatsapp_reminder_url',
        ]
        read_only_fields = ['id', 'whatsapp_reminder_url']

    def get_whatsapp_reminder_url(self, student):
        if not student.whatsapp_consent or student.monthly_fee is None:
            return None

        due_date = timezone.localdate() + timedelta(days=1)
        cycle_number = (
            (due_date.year - student.joining_date.year) * 12
            + due_date.month
            - student.joining_date.month
        )
        if (
            cycle_number < 1
            or monthly_due_date(student.joining_date, cycle_number) != due_date
        ):
            return None

        paid_amount = getattr(student, 'tomorrow_paid_amount', None) or Decimal('0.00')
        balance = student.monthly_fee - paid_amount
        phone_number = ''.join(
            character
            for character in student.phone
            if '0' <= character <= '9'
        )
        if (
            balance <= 0
            or not re.fullmatch(r'\+[0-9\s().-]+', student.phone.strip())
            or not 8 <= len(phone_number) <= 15
            or phone_number.startswith('0')
        ):
            return None

        message = (
            f'Hi {student.name}, a payment of {balance:.2f} is due tomorrow '
            f'({due_date.isoformat()}).'
        )
        return f'https://wa.me/{phone_number}?{urlencode({"text": message})}'

    def validate(self, attrs):
        if self.instance is None or not {
            'paid_hours_per_day',
            'joining_date',
            'monthly_fee',
        }.intersection(attrs):
            return attrs

        with transaction.atomic():
            student = Student.objects.select_for_update().get(
                pk=self.instance.pk,
                owner=self.instance.owner,
            )
            if (
                'joining_date' in attrs
                and attrs['joining_date'] != student.joining_date
                and student.payments.select_for_update().exists()
            ):
                raise serializers.ValidationError({
                    'joining_date': (
                        'Cannot change the joining date after recording payments.'
                    ),
                })

            if 'paid_hours_per_day' in attrs:
                new_daily_limit = attrs['paid_hours_per_day']
                if new_daily_limit is None:
                    if student.bookings.exists():
                        raise serializers.ValidationError({
                            'paid_hours_per_day': (
                                'Cannot clear paid hours while the student has bookings.'
                            ),
                        })
                else:
                    bookings_by_date = {}
                    for booking in student.bookings.select_for_update().all():
                        bookings_by_date.setdefault(
                            booking.booking_date,
                            [],
                        ).append(booking)

                    for daily_bookings in bookings_by_date.values():
                        booked_hours = sum(
                            (
                                new_daily_limit
                                if booking.full_day
                                else booking.duration_hours
                            )
                            for booking in daily_bookings
                        )
                        if booked_hours > new_daily_limit:
                            raise serializers.ValidationError({
                                'paid_hours_per_day': (
                                    'Cannot lower paid hours below the student’s '
                                    'existing bookings.'
                                ),
                            })

            if 'monthly_fee' in attrs:
                new_monthly_fee = attrs['monthly_fee']
                payments = student.payments.select_for_update().all()
                if new_monthly_fee != student.monthly_fee and payments.exists():
                    raise serializers.ValidationError({
                        'monthly_fee': (
                            'Cannot change the monthly fee after recording payments.'
                        ),
                    })
                if new_monthly_fee is None and payments.exists():
                    raise serializers.ValidationError({
                        'monthly_fee': (
                            'Cannot clear the monthly fee while the student has payments.'
                        ),
                    })
                if new_monthly_fee is not None:
                    payments_by_due_date = {}
                    for payment in payments:
                        payments_by_due_date[payment.due_date] = (
                            payments_by_due_date.get(
                                payment.due_date,
                                Decimal('0.00'),
                            )
                            + payment.amount
                        )
                    if any(
                        amount > new_monthly_fee
                        for amount in payments_by_due_date.values()
                    ):
                        raise serializers.ValidationError({
                            'monthly_fee': (
                                'Cannot lower the monthly fee below amounts already '
                                'paid for a billing cycle.'
                            ),
                        })
            return attrs
