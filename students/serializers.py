from decimal import Decimal

from django.db import transaction
from rest_framework import serializers

from students.models import Student


class StudentSerializer(serializers.ModelSerializer):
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
        ]
        read_only_fields = ['id']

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
