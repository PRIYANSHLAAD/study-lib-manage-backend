from datetime import datetime, timedelta
from decimal import Decimal
import random

from rest_framework import serializers

from bookings.models import Booking, LibraryTable
from students.models import Student


class LibraryTableSerializer(serializers.ModelSerializer):
    class Meta:
        model = LibraryTable
        fields = ['id', 'table_number']
        read_only_fields = ['id']

    def validate_table_number(self, value):
        tables = LibraryTable.objects.filter(
            owner=self.context['request'].user,
            table_number=value,
        )
        if self.instance:
            tables = tables.exclude(pk=self.instance.pk)
        if tables.exists():
            raise serializers.ValidationError(
                'This table number already exists in your library.',
            )
        return value


class BookingSerializer(serializers.ModelSerializer):
    table = serializers.PrimaryKeyRelatedField(
        queryset=LibraryTable.objects.all(),
        required=False,
    )
    student = serializers.PrimaryKeyRelatedField(
        queryset=Student.objects.all(),
    )

    class Meta:
        model = Booking
        fields = [
            'id',
            'student',
            'table',
            'booking_date',
            'full_day',
            'table_reserved',
            'start_time',
            'duration_hours',
        ]
        read_only_fields = ['id']

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        request = self.context.get('request')
        if request and request.user.is_authenticated:
            self.fields['student'].queryset = Student.objects.filter(
                owner=request.user,
            )
            self.fields['table'].queryset = LibraryTable.objects.filter(
                owner=request.user,
            )

    def validate(self, attrs):
        owner = self.context['request'].user
        instance = self.instance
        student = attrs.get('student', getattr(instance, 'student', None))
        booking_date = attrs.get(
            'booking_date',
            getattr(instance, 'booking_date', None),
        )
        full_day = attrs.get('full_day', getattr(instance, 'full_day', False))
        table_reserved = attrs.get(
            'table_reserved',
            getattr(instance, 'table_reserved', False),
        )
        start_time = attrs.get('start_time', getattr(instance, 'start_time', None))
        duration_hours = attrs.get(
            'duration_hours',
            getattr(instance, 'duration_hours', None),
        )
        table = attrs.get('table', getattr(instance, 'table', None))

        if table_reserved and not full_day:
            raise serializers.ValidationError({
                'table_reserved': 'Only full-day students can reserve a table.',
            })

        if full_day:
            if start_time is not None or duration_hours is not None:
                raise serializers.ValidationError({
                    'full_day': 'Full-day bookings do not use a start time or duration.',
                })
            if table_reserved and table is None:
                raise serializers.ValidationError({
                    'table': 'Choose a table to reserve for a full-day student.',
                })
        else:
            if start_time is None or duration_hours is None:
                raise serializers.ValidationError({
                    'start_time': 'Timed bookings need a start time and duration_hours.',
                })
            if table is None:
                raise serializers.ValidationError({
                    'table': 'Choose a table for a timed booking.',
                })
            self._validate_time_range(start_time, duration_hours)

        if student.paid_hours_per_day is None:
            raise serializers.ValidationError({
                'student': 'Set the student paid_hours_per_day before booking.',
            })
        student = self._lock_student(student, owner)

        if full_day and not table_reserved and (
            instance is None
            or booking_date != instance.booking_date
            or 'table' in attrs
        ):
            table = self._choose_available_table(owner, booking_date, instance)
            attrs['table'] = table
        elif table is None:
            raise serializers.ValidationError({
                'table': 'A table is required for this booking.',
            })

        self._lock_table(table, owner)
        self._validate_table_availability(
            table=table,
            booking_date=booking_date,
            full_day=full_day,
            start_time=start_time,
            duration_hours=duration_hours,
            instance=instance,
        )
        self._validate_daily_paid_hours(
            student=student,
            booking_date=booking_date,
            full_day=full_day,
            duration_hours=duration_hours,
            instance=instance,
        )
        return attrs

    @staticmethod
    def _lock_student(student, owner):
        return Student.objects.select_for_update().get(
            pk=student.pk,
            owner=owner,
        )

    @staticmethod
    def _validate_time_range(start_time, duration_hours):
        start = datetime.combine(datetime.min.date(), start_time)
        end = start + timedelta(
            microseconds=int(duration_hours * Decimal(3_600_000_000)),
        )
        if end.date() != start.date():
            raise serializers.ValidationError({
                'duration_hours': 'A timed booking must end on the same date.',
            })

    @staticmethod
    def _lock_table(table, owner):
        try:
            LibraryTable.objects.select_for_update().get(
                pk=table.pk,
                owner=owner,
            )
        except LibraryTable.DoesNotExist as exc:
            raise serializers.ValidationError({
                'table': 'This table is unavailable.',
            }) from exc

    def _choose_available_table(self, owner, booking_date, instance):
        tables = list(
            LibraryTable.objects.select_for_update()
            .filter(owner=owner)
            .order_by('table_number')
        )
        random.shuffle(tables)
        for table in tables:
            if not self._has_table_conflict(
                table,
                booking_date,
                True,
                None,
                None,
                instance,
            ):
                return table
        raise serializers.ValidationError({
            'table': 'No tables are available for this full-day booking.',
        })

    @staticmethod
    def _has_table_conflict(
        table,
        booking_date,
        full_day,
        start_time,
        duration_hours,
        instance,
    ):
        bookings = Booking.objects.filter(
            owner=table.owner,
            table=table,
            booking_date=booking_date,
        ).select_for_update()
        if instance:
            bookings = bookings.exclude(pk=instance.pk)

        for existing in bookings:
            if full_day or existing.full_day:
                return True

            existing_start = datetime.combine(booking_date, existing.start_time)
            existing_end = existing_start + timedelta(
                microseconds=int(
                    existing.duration_hours * Decimal(3_600_000_000)
                ),
            )
            new_start = datetime.combine(booking_date, start_time)
            new_end = new_start + timedelta(
                microseconds=int(duration_hours * Decimal(3_600_000_000)),
            )
            if new_start < existing_end and existing_start < new_end:
                return True
        return False

    def _validate_table_availability(
        self,
        table,
        booking_date,
        full_day,
        start_time,
        duration_hours,
        instance,
    ):
        if self._has_table_conflict(
            table,
            booking_date,
            full_day,
            start_time,
            duration_hours,
            instance,
        ):
            raise serializers.ValidationError({
                'table': 'This table already has an overlapping booking.',
            })

    @staticmethod
    def _validate_daily_paid_hours(
        student,
        booking_date,
        full_day,
        duration_hours,
        instance,
    ):
        bookings = Booking.objects.filter(
            owner=student.owner,
            student=student,
            booking_date=booking_date,
        ).select_for_update()
        if instance:
            bookings = bookings.exclude(pk=instance.pk)

        already_booked = sum(
            (
                student.paid_hours_per_day
                if booking.full_day
                else booking.duration_hours
            )
            for booking in bookings
        )
        requested_hours = (
            student.paid_hours_per_day if full_day else duration_hours
        )
        if already_booked + requested_hours > student.paid_hours_per_day:
            raise serializers.ValidationError({
                'duration_hours': (
                    'The booking exceeds this student’s paid hours per day.'
                ),
            })
